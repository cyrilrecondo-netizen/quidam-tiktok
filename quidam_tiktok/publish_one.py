"""Publie une vidéo déjà générée : python -m quidam_tiktok.publish_one out/31706.mp4"""
import sys

from . import buffer


def main():
    video = sys.argv[1]
    txt = video[:-4] + ".txt"
    caption = open(txt, encoding="utf-8").read().split("\n---")[0].strip()
    buffer.publish_tiktok(video, caption)


if __name__ == "__main__":
    main()
