#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
apply_checklist.py — فهرست گونه‌های سایت را با «Field Guide Checklist» (آخرین
به‌روزرسانی چک‌لیست پستانداران ایران) هماهنگ می‌کند و data/species.json را
بازمی‌سازد.

از این به بعد **چک‌لیست مرجعِ فهرست است**، نه فیلتر «Iran» روی CSV رسمی MDD:
  - گونه‌هایی که در چک‌لیست هستند → در سایت هستند (ترتیب سایت = ترتیب چک‌لیست)
  - گونه‌هایی که در چک‌لیست نیستند → از سایت حذف می‌شوند
  - نام علمی، نام انگلیسی، نام فارسی گونه و نام فارسی راسته/تیره → از چک‌لیست
  - بقیه‌ی فیلدها (رده‌بندی کامل، تیپ، مترادف‌ها، IUCN، پراکنش جهانی، …) برای
    گونه‌های قبلی دست‌نخورده می‌مانند و برای گونه‌های تازه از CSV رسمی MDD
    ساخته می‌شوند (همان record_from_row() در mdd_iran_to_json.py)
  - گونه‌ای که در MDD هم نباشد، با حداقل داده ساخته می‌شود (IUCN = NE، بدون
    پراکنش جهانی) و در گزارش پایانی مشخص می‌شود.

شناسه‌ی (permalink) گونه‌های قبلی ثابت می‌ماند؛ گونه‌های تازه IR0211, ... می‌گیرند.

استفاده:
    python3 apply_checklist.py مسیر/Field_Guide_Checklist.xlsx مسیر/MDD_v2.x.csv [data/species.json]

بعد از آن، اکسل دیتابیس را از روی JSON تازه بسازید:
    python3 scripts/build_database_template.py
"""

import copy
import csv
import datetime
import json
import re
import sys
from pathlib import Path

from openpyxl import load_workbook

from mdd_iran_to_json import record_from_row

# اگر چک‌لیست نام علمی را متفاوت از رکورد فعلی سایت نوشته باشد (همان گونه، رده‌بندی
# متفاوت/املای متفاوت)، رکورد قبلی با همین نام قدیمی پیدا و نام علمی‌اش به‌روز می‌شود.
SITE_RENAMES = {
    "Eptesicus serotinus": "Cnephaeus serotinus",   # MDD: جنس Cnephaeus
    "Scarturus euphratica": "Scarturus euphraticus",  # املای ماده/نر در epithet
}

# املای چک‌لیست برخلاف نام معتبر MDD است؛ نام معتبر MDD استفاده می‌شود (در گزارش هشدار می‌دهد).
MDD_SPELLING_FIXES = {
    "Dugong dugong": "Dugong dugon",
}

# خطای شناخته‌شده در خودِ چک‌لیست: نام فارسی تیره‌ی Mustelidae در فایل رونوشتِ
# «راکون‌سانان» (نام Procyonidae) است. تا اصلاح منبع، خالی می‌ماند.
FA_FAMILY_OVERRIDES = {"Mustelidae": None}

SOURCE_LABEL = "Field Guide Checklist"


def die(msg):
    print(f"خطا: {msg}", file=sys.stderr)
    sys.exit(1)


def norm(s):
    if s is None:
        return None
    s = re.sub(r"\s+", " ", str(s).replace("\xa0", " ")).strip()
    return s or None


def parse_checklist(path):
    wb = load_workbook(path, data_only=True)
    ws = wb.worksheets[0]
    orders, families, species = {}, {}, []
    cur_order = cur_family = None
    for row in ws.iter_rows(min_row=2, values_only=True):
        no, a, b, c = row[0], norm(row[1]), norm(row[2]), norm(row[3])
        if no is None:
            if c is not None and str(c).isdigit():          # ردیف راسته: لاتین | فارسی | تعداد
                cur_order = a
                orders[a] = b
            elif a is None and b is None and c is None:
                continue
            else:                                           # ردیف تیره (دو چیدمان در فایل)
                latin, fa = (b, c) if a is None else (a, b)
                cur_family = latin
                families[latin] = fa
            continue
        species.append({
            "no": int(no), "sci": a, "en": b, "fa": c,
            "order": cur_order, "family": cur_family,
        })
    return orders, families, species


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 3:
        die("استفاده: python3 apply_checklist.py چک‌لیست.xlsx MDD.csv [species.json]")

    xlsx_path = Path(sys.argv[1])
    mdd_path = Path(sys.argv[2])
    json_path = Path(sys.argv[3]) if len(sys.argv) > 3 else (
        Path(__file__).resolve().parent.parent / "data" / "species.json"
    )
    for p in (xlsx_path, mdd_path, json_path):
        if not p.exists():
            die(f"فایل پیدا نشد: {p}")

    orders, families, checklist = parse_checklist(xlsx_path)
    if not checklist:
        die("هیچ گونه‌ای در چک‌لیست خوانده نشد — قالب فایل تغییر کرده؟")

    seen = {}
    for s in checklist:
        if s["sci"] in seen:
            die(f"نام علمی «{s['sci']}» دو بار در چک‌لیست آمده (ردیف‌های {seen[s['sci']]} و {s['no']})")
        seen[s["sci"]] = s["no"]

    fa_family_dups = {}
    for latin, fa in families.items():
        if fa:
            fa_family_dups.setdefault(fa, []).append(latin)
    for fa, latins in fa_family_dups.items():
        if len(latins) > 1:
            unresolved = [l for l in latins if l not in FA_FAMILY_OVERRIDES]
            if unresolved == latins:
                print(f"هشدار: نام فارسی تیره‌ی «{fa}» برای چند تیره تکرار شده: {latins}", file=sys.stderr)
    for latin, fa in FA_FAMILY_OVERRIDES.items():
        if latin in families:
            families[latin] = fa

    old_data = json.loads(json_path.read_text(encoding="utf-8"))
    old_by_sci = {sp["scientificName"]: sp for sp in old_data["species"]}

    with mdd_path.open(encoding="utf-8") as f:
        mdd_rows = {r["sciName"].replace("_", " "): r for r in csv.DictReader(f)}

    max_id = max(int(sp["id"][2:]) for sp in old_data["species"] if re.fullmatch(r"IR\d+", sp["id"]))
    next_id = max_id + 1

    report = {"kept": 0, "renamed": [], "new_mdd": [], "new_minimal": [], "spelling": [], "removed": []}
    used_old = set()
    out = []

    for item in checklist:
        sci = item["sci"]
        mdd_name = MDD_SPELLING_FIXES.get(sci, sci)
        if mdd_name != sci:
            report["spelling"].append((sci, mdd_name))
        site_old_name = SITE_RENAMES.get(sci)

        rec = None
        note = None
        if sci in old_by_sci or (site_old_name and site_old_name in old_by_sci):
            key = sci if sci in old_by_sci else site_old_name
            rec = copy.deepcopy(old_by_sci[key])
            used_old.add(key)
            if key != sci:
                report["renamed"].append((key, sci, rec["id"]))
                prev = rec["nomenclature"].get("taxonomyNotes")
                rename_note = f"نام علمی در {SOURCE_LABEL}: {sci}؛ در MDD: {key}."
                rec["nomenclature"]["taxonomyNotes"] = f"{rename_note} {prev}" if prev else rename_note
            else:
                report["kept"] += 1
        elif mdd_name in mdd_rows:
            rec = record_from_row(mdd_rows[mdd_name], f"IR{next_id:04d}")
            next_id += 1
            countries = list(rec["distribution"]["countries"])
            if "Iran" in countries:
                note = None
            elif "Iran?" in countries:
                countries = ["Iran" if c == "Iran?" else c for c in countries]
                note = ("در MDD (نسخه‌ی ۲٫۵) حضور این گونه در ایران نامطمئن (؟) ثبت شده؛ "
                        f"در {SOURCE_LABEL} تأیید شده است.")
            else:
                countries.append("Iran")
                note = ("ایران در فهرست کشورهای این گونه در MDD (نسخه‌ی ۲٫۵) نیست؛ "
                        f"حضور آن در ایران بر پایه‌ی {SOURCE_LABEL} ثبت شده است.")
            rec["distribution"]["countries"] = countries
            rec["worldDistribution"] = countries
            rec["endemic"] = countries == ["Iran"]
            report["new_mdd"].append((sci, rec["id"], "uncertain→confirmed" if "؟" in (note or "") else ("added Iran" if note else "in MDD")))
        else:
            genus, _, epithet = sci.partition(" ")
            rec = record_from_row({
                "sciName": sci.replace(" ", "_"), "order": item["order"], "family": item["family"],
                "genus": genus, "specificEpithet": epithet, "mainCommonName": item["en"],
                "iucnStatus": "NE", "extinct": "0", "domestic": "0", "flagged": "0",
                "countryDistribution": "",
            }, f"IR{next_id:04d}")
            next_id += 1
            rec["endemic"] = False
            note = (f"این گونه در MDD (نسخه‌ی ۲٫۵) رکوردی ندارد و فقط بر پایه‌ی {SOURCE_LABEL} ثبت شده؛ "
                    "رده‌بندی بالاتر، وضعیت IUCN و پراکنش جهانی هنوز تکمیل نشده است.")
            report["new_minimal"].append((sci, rec["id"]))

        if note:
            prev = rec["distribution"].get("notes")
            rec["distribution"]["notes"] = f"{note} {prev}" if prev else note
            rec["distribution"]["notesCitation"] = rec["distribution"].get("notesCitation") or SOURCE_LABEL

        # --- فیلدهایی که مرجعشان چک‌لیست است ---
        genus, _, epithet = mdd_name.partition(" ")
        rec["scientificName"] = mdd_name if mdd_name != sci else sci
        rec["genus"], rec["specificEpithet"] = genus, epithet
        rec["order"], rec["family"] = item["order"], item["family"]
        rec["taxonomy"]["order"], rec["taxonomy"]["family"] = item["order"], item["family"]
        rec["faOrder"] = orders.get(item["order"])
        rec["faFamily"] = families.get(item["family"])
        rec["faName"] = item["fa"] or ""
        rec["checklistNo"] = item["no"]

        prev_en = rec.get("enName") or ""
        if item["en"]:
            others = list(rec.get("otherCommonNames") or [])
            if prev_en and prev_en.lower() != item["en"].lower():
                others.insert(0, prev_en)
            rec["enName"] = item["en"]
            rec["otherCommonNames"] = [n for i, n in enumerate(others)
                                       if n.lower() != item["en"].lower() and n not in others[:i]]
        out.append(rec)

    out.sort(key=lambda r: r["checklistNo"])
    report["removed"] = [(sp["id"], sp["scientificName"], sp["enName"])
                         for sp in old_data["species"] if sp["scientificName"] not in used_old]

    n_fa = sum(1 for r in out if r["faName"])
    data = {
        "meta": {
            "version": "checklist-1",
            "updated": datetime.date.today().isoformat(),
            "note": (
                f"{len(out)} گونه، هماهنگ با آخرین به‌روزرسانی «{SOURCE_LABEL}» (فهرست، نام علمی، "
                "نام انگلیسی و نام فارسی گونه‌ها و راسته/تیره‌ها از چک‌لیست؛ رده‌بندی کامل، نمونه‌ی تیپ، "
                "مترادف‌ها، IUCN و پراکنش جهانی از Mammal Diversity Database نسخه‌ی ۲٫۵ — برای گونه‌هایی که "
                "در آن پایگاه رکورد دارند). با scripts/apply_checklist.py ساخته شده؛ دستی ویرایش نکنید. "
                "پراکنش در سطح استان هنوز جمع‌آوری نشده."
            ),
            "source": f"{SOURCE_LABEL}؛ Mammal Diversity Database v2.5",
        },
        "species": out,
    }
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"نوشته شد: {json_path}")
    print(f"  {len(out)} گونه ({n_fa} با نام فارسی) — {report['kept']} بدون تغییر در هویت، "
          f"{len(report['renamed'])} تغییر نام علمی، {len(report['new_mdd'])} تازه (با رکورد MDD)، "
          f"{len(report['new_minimal'])} تازه (فقط چک‌لیست)، {len(report['removed'])} حذف‌شده")
    for label, key in (("تغییر نام علمی", "renamed"), ("تازه با رکورد MDD", "new_mdd"),
                       ("تازه فقط از چک‌لیست (بدون رکورد MDD)", "new_minimal"),
                       ("املای چک‌لیست ≠ نام معتبر MDD", "spelling"), ("حذف‌شده از سایت", "removed")):
        if report[key]:
            print(f"\n{label}:")
            for r in report[key]:
                print("  ", *r)


if __name__ == "__main__":
    main()
