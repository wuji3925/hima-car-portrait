"""从商城归档中选取指定车型、指定车色的原始参考图。"""
import argparse
import json
from pathlib import Path


def reference_group(workspace, model, color):
    archive = (workspace / '车型及颜色参考').resolve()
    records = json.loads((workspace / '车型及颜色参考_归档记录/图片完整清单.json').read_text())
    matches = sorted(
        (item for item in records if item['model'] == model and item['color'] == color),
        key=lambda item: item['order'],
    )
    if not matches:
        raise ValueError(f'参考归档中没有 {model} / {color}')
    group = []
    for item in matches:
        relative = Path(item['file'])
        image = (archive / relative).resolve()
        if relative.parts[:2] != (model, color) or not image.is_relative_to(archive / model / color):
            raise ValueError(f'参考图目录与所选车型、车色不符：{relative}')
        if not image.is_file():
            raise FileNotFoundError(image)
        group.append({'order': item['order'], 'file': str(image.relative_to(workspace)), 'source': item['url']})
    return group


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model')
    parser.add_argument('color')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    print(json.dumps(reference_group(root, args.model, args.color), ensure_ascii=False, indent=2))
