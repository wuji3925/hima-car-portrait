"""核对仓库内登记的素材和源索引，不改写已提交的真值包。"""
import json

import build_manifest


def main() -> int:
    expected = json.loads(build_manifest.MANIFEST.read_text(encoding="utf-8"))
    current = build_manifest.build()
    expected.pop("generated_at", None)
    current.pop("generated_at", None)
    changed = sorted(key for key in expected.keys() | current.keys()
                     if expected.get(key) != current.get(key))
    if changed:
        print("源索引、素材与真值包不一致，请核对", ", ".join(changed))
        return 1
    print("素材和索引与真值包一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
