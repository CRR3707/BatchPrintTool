"""Convert Word/Excel files to PDF so preview and printing share one renderer."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

import i18n
from i18n import tr


WORD_SUFFIXES = {".doc", ".docx", ".docm", ".rtf", ".odt"}
EXCEL_SUFFIXES = {".xls", ".xlsx", ".xlsm", ".xltx", ".xltm"}
PDF_SUFFIXES = {".pdf"}
SUPPORTED_SUFFIXES = PDF_SUFFIXES | WORD_SUFFIXES | EXCEL_SUFFIXES


class ConversionError(RuntimeError):
    pass


def document_kind(path: str | os.PathLike) -> str | None:
    suffix = Path(path).suffix.lower()
    if suffix in PDF_SUFFIXES:
        return "pdf"
    if suffix in WORD_SUFFIXES:
        return "word"
    if suffix in EXCEL_SUFFIXES:
        return "excel"
    return None


def kind_label(kind: str) -> str:
    return {"pdf": "PDF", "word": "Word", "excel": "Excel"}.get(kind, tr("文件"))


def _soffice_path() -> str | None:
    found = shutil.which("soffice") or shutil.which("soffice.com")
    if found:
        return found
    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LibreOffice" / "program" / "soffice.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "LibreOffice" / "program" / "soffice.exe",
    ]
    return next((str(path) for path in candidates if path.is_file()), None)


def converter_available(kind: str | None = None) -> bool:
    if _soffice_path():
        return True
    if sys.platform != "win32":
        return False
    try:
        import winreg
    except ImportError:
        return False
    keys = []
    if kind in (None, "word"):
        keys.append(r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\WINWORD.EXE")
    if kind in (None, "excel"):
        keys.append(r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\EXCEL.EXE")
    for key in keys:
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(root, key) as handle:
                    winreg.QueryValue(handle, None)
                    return True
            except OSError:
                continue
    return False


def _output_path(src: Path, out_dir: Path) -> Path:
    digest = hashlib.sha1(str(src).encode("utf-8", "surrogatepass")).hexdigest()[:8]
    return out_dir / f"{src.stem}-{digest}.pdf"


def _convert_word_com(src: Path, out: Path) -> None:
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    app = None
    document = None
    try:
        last_error = None
        for progid in ("Word.Application", "KWPS.Application"):
            try:
                app = win32com.client.DispatchEx(progid)
                break
            except Exception as exc:
                last_error = exc
        if app is None:
            raise ConversionError(str(last_error or tr("无法启动 Word")))
        app.Visible = False
        app.DisplayAlerts = 0
        try:
            app.AutomationSecurity = 3
        except Exception:
            pass
        document = app.Documents.Open(
            str(src), ReadOnly=True, AddToRecentFiles=False, ConfirmConversions=False)
        try:
            document.ExportAsFixedFormat(OutputFileName=str(out), ExportFormat=17)
        except Exception:
            try:
                document.SaveAs2(str(out), FileFormat=17)
            except Exception:
                document.SaveAs(str(out), FileFormat=17)
    finally:
        if document is not None:
            try:
                document.Close(False)
            except Exception:
                pass
        if app is not None:
            try:
                app.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()


def _convert_excel_com(src: Path, out: Path) -> None:
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    app = None
    workbook = None
    try:
        last_error = None
        for progid in ("Excel.Application", "KET.Application"):
            try:
                app = win32com.client.DispatchEx(progid)
                break
            except Exception as exc:
                last_error = exc
        if app is None:
            raise ConversionError(str(last_error or tr("无法启动 Excel")))
        app.Visible = False
        app.DisplayAlerts = False
        workbook = app.Workbooks.Open(str(src), ReadOnly=True, UpdateLinks=0)
        workbook.ExportAsFixedFormat(0, str(out))
    finally:
        if workbook is not None:
            try:
                workbook.Close(False)
            except Exception:
                pass
        if app is not None:
            try:
                app.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()


def _convert_libreoffice(src: Path, out: Path, cancel=None) -> None:
    soffice = _soffice_path()
    if not soffice:
        raise ConversionError(tr("未找到 LibreOffice"))
    with tempfile.TemporaryDirectory(prefix="bpt-lo-") as folder:
        command = [
            soffice, "--headless", "--nologo", "--nodefault", "--nolockcheck",
            "--convert-to", "pdf", "--outdir", folder, str(src),
        ]
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        process = subprocess.Popen(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        started = time.monotonic()
        while process.poll() is None:
            if cancel and cancel():
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                raise ConversionError(tr("已取消转换。"))
            if time.monotonic() - started > 180:
                process.kill()
                raise ConversionError(tr("LibreOffice 转换超过 180 秒，已停止。"))
            time.sleep(0.2)
        if process.returncode != 0:
            raise ConversionError(tr("LibreOffice 转换失败（退出码 {p0}）。", p0=process.returncode))
        candidates = list(Path(folder).glob("*.pdf"))
        if not candidates:
            raise ConversionError(tr("LibreOffice 没有生成 PDF 文件。"))
        shutil.copyfile(candidates[0], out)


def convert_to_pdf(src: str | os.PathLike, out_dir: str | os.PathLike, *, cancel=None) -> str:
    source = Path(src).resolve()
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    kind = document_kind(source)
    if kind not in ("word", "excel"):
        raise ConversionError(tr("只有 Word 和 Excel 文件需要转换。"))
    if not source.is_file():
        raise ConversionError(tr("文件不存在。"))
    output = _output_path(source, folder)
    errors: list[str] = []
    if sys.platform == "win32":
        try:
            if kind == "word":
                _convert_word_com(source, output)
            else:
                _convert_excel_com(source, output)
        except Exception as exc:
            errors.append(tr("Office 转换失败：{p0}", p0=exc))
            try:
                if output.exists():
                    output.unlink()
            except OSError:
                pass
    try:
        if not output.is_file() or output.stat().st_size == 0:
            _convert_libreoffice(source, output, cancel=cancel)
    except Exception as exc:
        errors.append(tr("LibreOffice 转换失败：{p0}", p0=exc))
    if not output.is_file() or output.stat().st_size == 0:
        if not converter_available(kind):
            raise ConversionError(tr(
                "未找到 Microsoft Office 或 LibreOffice。\n"
                "Word/Excel 文件需要先安装 Office 或 LibreOffice 才能预览和打印；也可以先另存为 PDF 再添加。"
            ))
        raise ConversionError(tr("转换 Word/Excel 失败。") + ("\n" + "\n".join(errors) if errors else ""))
    return str(output)


def worker_main(argv: list[str]) -> int:
    """CLI entry used in a child process so Office COM cannot crash the UI."""
    i18n.initialize()
    if len(argv) != 3:
        return 2
    source, out_dir, result_path = argv
    try:
        pdf = convert_to_pdf(source, out_dir)
        payload = {"ok": True, "pdf": pdf}
        code = 0
    except Exception as exc:
        payload = {"ok": False, "error": str(exc)}
        code = 1
    try:
        Path(result_path).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return code


def convert_document(src: str | os.PathLike, out_dir: str | os.PathLike, *, cancel=None) -> str:
    """Run Office/LibreOffice conversion in a disposable child process."""
    folder = str(out_dir)
    Path(folder).mkdir(parents=True, exist_ok=True)
    result_path = str(Path(folder) / f".convert-result-{uuid.uuid4().hex}.json")
    if getattr(sys, "frozen", False):
        command = [sys.executable, "--convert", str(src), folder, result_path]
    else:
        worker = Path(__file__).with_name("convert_worker.py")
        command = [sys.executable, str(worker), str(src), folder, result_path]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace",
        creationflags=creationflags,
    )
    started = time.monotonic()
    while process.poll() is None:
        if cancel and cancel():
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
            try:
                os.unlink(result_path)
            except OSError:
                pass
            raise ConversionError(tr("已取消转换。"))
        if time.monotonic() - started > 240:
            process.kill()
            try:
                os.unlink(result_path)
            except OSError:
                pass
            raise ConversionError(tr("转换超过 240 秒，已停止。"))
        time.sleep(0.2)
    stdout, stderr = process.communicate()
    payload = None
    try:
        text = Path(result_path).read_text(encoding="utf-8")
        payload = json.loads(text)
    except (OSError, ValueError):
        payload = None
    finally:
        try:
            os.unlink(result_path)
        except OSError:
            pass
    if not isinstance(payload, dict) or "ok" not in payload:
        detail = (stderr or stdout or "").strip()
        raise ConversionError(tr("转换进程异常退出。") + (f"\n{detail}" if detail else ""))
    if not payload.get("ok"):
        raise ConversionError(payload.get("error") or tr("转换失败。"))
    pdf = str(payload.get("pdf") or "")
    if not pdf or not Path(pdf).is_file():
        raise ConversionError(tr("转换进程没有生成 PDF 文件。"))
    return pdf

