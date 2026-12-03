"""打包产物静态校验：确认拖放代码真的进了 exe。

背景：MSViewer 是 onefile 打包，主脚本在 CArchive 顶层，被 import 的模块
在 PYZ 里。这里把主脚本抽出来反序列化，检查符号表里有没有
dragEnterEvent / dropEvent / add_paths / setAcceptDrops。
"""
import marshal
import sys

from PyInstaller.archive.readers import CArchiveReader

EXE = "dist/MSViewer.exe"

fails = []


def check(name, got, want=True):
    ok = got == want
    print(("  OK  " if ok else "  FAIL") + f"  {name}: {got!r}")
    if not ok:
        fails.append(name)


def collect(code):
    """收集所有 code object 里的名字，以及所有字符串常量（含 tuple 内的）。"""
    names = set()
    strings = []

    def walk(co):
        names.update(co.co_names)
        for c in co.co_consts:
            if isinstance(c, str):
                strings.append(c)
            elif isinstance(c, tuple):
                for x in c:
                    if isinstance(x, str):
                        strings.append(x)
            elif hasattr(c, "co_names"):
                walk(c)

    walk(code)
    return names, strings


def main():
    arc = CArchiveReader(EXE)
    names, strings = collect(marshal.loads(arc.extract("msviewer_app")))
    joined = " ".join(strings)

    print("[A] 主脚本里能找到拖放方法名")
    for n in ("dragEnterEvent", "dragMoveEvent", "dropEvent", "add_paths",
              "setAcceptDrops"):
        check(n, n in names)

    print("[B] DRAG_EXTS 四种格式都在常量里")
    for ext in (".mzxml", ".mzml", ".raw", ".wiff"):
        check(ext, ext in strings)

    print("[C] 不含本机测试路径")
    for bad in ("ZB02145706", r"E:\temp_mzxml"):
        # 期望「出现在里面」为 False
        check(f"无 {bad} 残留", bad in joined, False)

    print()
    if fails:
        print("FAILED: " + ", ".join(fails))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
