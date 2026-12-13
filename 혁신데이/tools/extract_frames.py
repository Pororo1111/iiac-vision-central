"""유튜브 원본을 받고 프레임을 뽑는다.

사용: python extract_frames.py <URL> [값]
  값이 1 미만이면 장면 전환 임계값(기본 0.3, 편집된 영상용),
  1 이상이면 그 초마다 한 장(끊김 없는 워킹투어 영상용).
"""
import subprocess
import sys
from pathlib import Path

import yt_dlp

ROOT = Path(__file__).resolve().parents[1]
RAW, FRAMES = ROOT / 'refs' / 'raw', ROOT / 'refs' / 'frames'


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    url, threshold = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else '0.3'
    RAW.mkdir(parents=True, exist_ok=True)
    options = {
        'format': 'bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]',
        'outtmpl': str(RAW / '%(id)s.%(ext)s'),
        'merge_output_format': 'mp4',
    }
    with yt_dlp.YoutubeDL(options) as downloader:
        info = downloader.extract_info(url, download=True)
    video = RAW / f"{info['id']}.mp4"
    out = FRAMES / info['id']
    select = f"select='gt(scene,{threshold})'" if float(threshold) < 1 else f'fps=1/{threshold}'
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        'ffmpeg', '-y', '-i', str(video),
        '-vf', select, '-fps_mode', 'vfr', '-q:v', '2',
        str(out / '%04d.jpg'),
    ], check=True)
    print(f'{len(list(out.glob("*.jpg")))}장 추출: {out}')


if __name__ == '__main__':
    main()
