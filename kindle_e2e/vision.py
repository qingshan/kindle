"""Framebuffer OCR helpers; never log or persist recognized page text."""

import csv
import io
import re
import subprocess
import time

from .selectors import text_point


def ocr(png):
    result = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "11", "tsv"],
                            input=png, capture_output=True, check=True, timeout=30)
    return [row for row in csv.DictReader(io.StringIO(result.stdout.decode()), delimiter="\t")
            if row.get("text", "").strip() and row.get("conf", "-1") != "-1"]


def visible(words, phrase):
    content = " ".join(row["text"] for row in words)
    normalized = re.sub(r"[^a-z0-9]+", " ", content.lower()).strip()
    wanted = re.sub(r"[^a-z0-9]+", " ", phrase.lower()).strip()
    return " " + wanted + " " in " " + normalized + " "


def wait_text(device, phrase, present=True, timeout=20):
    deadline = time.monotonic() + timeout
    while True:
        words = ocr(device.screenshot())
        if visible(words, phrase) == present:
            return words
        if time.monotonic() >= deadline:
            raise AssertionError("visible text condition failed for {!r}".format(phrase))
        time.sleep(.6)


def click_text(device, label):
    words = ocr(device.screenshot())
    point = text_point(words, label)
    device.tap(*point)
    print("tapped {} at {},{}".format(label, *point))
