"""Relevance rules: is this event a reason to offer software, data, embedded or team capacity?

Applied to every stored item on each run, so the rules also clean what was collected earlier.
tune(item) returns the item (possibly with a corrected score and angle) or None to drop it.

The principle: a regulator's approval or a finished study is the END of someone else's work, not a need
for ours. What counts is a problem to fix (software recall, vulnerability), fresh money or a won contract
that has to be delivered, a migration, hiring that outruns the team, or growth in a target segment.
"""
import re

BIG = re.compile(r"\b(siemens|ge (healthcare|medical|precision)|philips|medtronic|abbott|boston scientific|johnson ?& ?johnson|"
                 r"stryker|baxter|becton|bd\b|fujifilm|canon|olympus|hitachi|toshiba|samsung|roche|novartis|pfizer|"
                 r"st\.? jude|biosense webster|zimmer|smith ?& ?nephew|intuitive surgical|varian|beckman coulter|"
                 r"ibm|oracle|accenture|atos|microsoft|sap\b|deloitte|ernst|\bey\b|kpmg|pwc|capgemini|sopra|t-systems|"
                 r"bechtle|softwareone|computacenter|specialist computer centres|cancom|dell|hewlett|hp inc|lenovo|cisco|"
                 r"bank of china|bank of baroda|state bank of india|hsbc|ubs\b|jpmorgan|citibank|santander|bnp paribas)\b", re.I)

SOFT = re.compile(r"software|digital|\bai\b|artificial intelligence|machine learning|algorithm|\bapp\b|application|platform|cloud|"
                  r"\bdata\b|analytics|wearable|sensor|monitor|remote|connected|telehealth|imaging software|guidance|navigation|firmware", re.I)
DRUG = re.compile(r"\b(drug|vaccine|antibod|therapeut|compound|molecule|tablet|injection|biologic|small molecule|gene therapy|"
                  r"cell therapy|peptide|formulation|sweet protein|food|supplement)\b", re.I)
TED_IT = re.compile(r"software|IT services|information system|programming|development|implementation|maintenance|integration|"
                    r"platform|portal|application|digital|data|web|internet|computer-related services|systems and support", re.I)
TED_NO = re.compile(r"licen[cs]|subscription|renewal|printer|plotters|snow|furniture|teaching (equipment|supplies)|computer equipment|"
                    r"personal computers|servers|network (equipment|components)|switches|firewall|cleaning|legal services|construction|"
                    r"vehicle|graphic design|school books|transmission apparatus|health and safety|research services|repair and maintenance of measuring", re.I)
CPSC_SOFT = re.compile(r"firmware|software|\bapp\b|bluetooth|wi-?fi|smart|connected|electronic control|controller", re.I)
CPSC_POWER = re.compile(r"batter(y|ies)|lithium|charg(er|ing)|power (bank|station|supply)|e-?bike|scooter", re.I)


def tune(i):
    src, sig, text = i.get("source"), i.get("signal"), f"{i.get('company', '')} {i.get('detail', '')}"
    big = bool(BIG.search(i.get("company", "")))
    if i.get("news"):
        # news feed: drop approvals of drugs, food and studies that are not about devices or software
        if re.search(r"FDA|EMA|approv|clearance|phase [123i]+|clinical trial", text, re.I) and DRUG.search(text) and not SOFT.search(text):
            return None
        return i
    if src == "openfda" and sig == "fda_510k":
        # a clearance is finished work: weak signal, only for software devices of non-giant companies
        if big or not SOFT.search(text):
            return None
        i["score"] = min(i.get("score") or 0, 60)
        i["angle"] = "Продукт щойно отримав допуск FDA: вихід на ринок — інтеграції, хмара, companion app, масштабування команди (слабкий сигнал)"
    elif src == "pma":
        if big:
            return None
        i["score"] = min(i.get("score") or 0, 58)
        i["angle"] = "Компанія регулярно оновлює ПЗ пристрою класу III: потрібна стабільна software-команда (слабкий сигнал)"
    elif src == "ctgov":
        if not SOFT.search(text) or DRUG.search(text):
            return None  # drug studies and devices without software are not our work
        i["score"] = min(i.get("score") or 0, 55)
    elif src == "nih":
        if DRUG.search(text) and not SOFT.search(text):
            return None
        if not SOFT.search(text) and not re.search(r"device|system|diagnostic", text, re.I):
            return None
    elif src == "ted":
        if big or TED_NO.search(i.get("detail", "")) or not TED_IT.search(i.get("detail", "")):
            return None
    elif src == "usaspending" and sig == "award":
        return None  # government purchase of equipment is a sale for them, not a need for us
    elif src == "sec":
        d = i.get("detail", "")
        if "Pooled Investment Fund" in d:
            return None  # funds live in the Investors tab
        if re.search(r"Pharmaceuticals|REITS|Real Estate|Oil|Gas|Mining|Restaurants|Retailing|Lodging", d):
            return None
        if "Biotechnology" in d:
            i["score"] = min(i.get("score") or 0, 60)
            i["icp"] = "HLT-3"
            i["angle"] = "Біотех після раунду: data-платформа для досліджень, пайплайни, автоматизація лабораторних процесів (лише якщо є цифрова складова)"
    elif src == "cpsc":
        if re.search(r"\btoys?\b|children|kids|baby|infant", text, re.I):
            return None  # toy and baby-product importers are not engineering buyers
        if CPSC_SOFT.search(text):
            pass
        elif CPSC_POWER.search(text):
            i["score"] = min(i.get("score") or 0, 62)
            i["angle"] = "Відкликання через батарею / заряджання: firmware керування живленням, BMS, тестування (слабший сигнал)"
        else:
            return None
    elif src == "news_co":
        t = i.get("detail", "")
        if big:
            return None
        if i.get("signal") == "ma" and re.search(r"\b(director|insider|shareholder)\b.*\b(buys|sells|purchase)\b|\bstock\b", t, re.I):
            return None
        if i.get("signal") == "product" and not re.search(r"digital|app|online|platform|mobile|AI|data|wealth|portal", t, re.I):
            return None
    elif src == "cisa":
        if re.search(r"\b(library|open ?source|pydicom|openplc)\b", text, re.I):
            return None
    return i
