#!/usr/bin/env python3
"""One-off: writes data/curated.json with the first researched leads.
After launch, curated.json is maintained by Claude's daily research run."""
import json, os, re

FDA_R = "https://api.fda.gov/device/recall.json?search=root_cause_description:%22Software+design%22+AND+recalling_firm:%22{}%22&limit=5"
FDA_K = "https://api.fda.gov/device/510k.json?search=applicant:%22{}%22&limit=5"
SEG = {"HLT-1": "healthtech", "HLT-3": "healthtech", "IND-1": "industrial", "FIN-1": "fintech", "PRT": "partners"}
GAP = "FDA Cyber & Software Gap Review"
POST = "После клиранса: интеграции, масштаб, валидационный пакет AI"

rows = [
 # company, icp, country, size, signal, date, detail, angle, score, url
 ("Beta Bionics","HLT-1","США","startup","fda_recall","2026-H2","Software-отзыв + новый 510(k) на программное устройство","Два сигнала сразу: растут и болеют качеством ПО. Embedded + companion app",93,FDA_K.format("Beta+Bionics")),
 ("Nova Biomedical","HLT-1","США","mid","fda_recall","2026-H2","5 отзывов FDA с причиной «Software design» за полгода","Системная проблема процесса: "+GAP,90,FDA_R.format("Nova+Biomedical+Corporation")),
 ("Intelerad Medical Systems","HLT-1","Канада","mid","fda_recall","2026-09-05","3 software-отзыва, в т.ч. IntelePACS InteleConnect (Z-0186-2027)","PACS и портал: модернизация, кибер-аудит, валидация релизов",88,FDA_R.format("Intelerad")),
 ("Tandem Diabetes Care","HLT-1","США","mid","fda_recall","2026-H2","2 software-отзыва (инсулиновые помпы)","Embedded + companion app: SBOM, OTA, кибер",86,FDA_R.format("Tandem+Diabetes")),
 ("Avicenna.AI","HLT-1","Франция","startup","fda_510k","2026-Q4","2 новых 510(k) по радиологии (AI)",POST,86,FDA_K.format("Avicenna.Ai")),
 ("CMR Surgical","HLT-1","Великобритания","mid","fda_recall","2026-H2","Software-отзыв хирургического робота","Европа, робототехника: embedded и киберподача в FDA",84,FDA_R.format("CMR+SURGICAL")),
 ("UAB Ligence","HLT-1","Литва","startup","fda_510k","2026-Q4","Новый 510(k): AI для эхокардиографии","Выход в США: команда, кибер для FDA",84,FDA_K.format("Ligence")),
 ("Merge Healthcare","HLT-1","США","mid","fda_recall","2026-H2","3 отзыва FDA «Software design»",GAP,82,FDA_R.format("Merge+Healthcare")),
 ("Munevo","HLT-1","Германия","startup","fda_recall","2026-H2","Software-отзыв устройства управления","DACH-стартап: embedded-команда, CRA / FDA кибер",82,FDA_R.format("MUNEVO")),
 ("Rivanna Medical","HLT-1","США","startup","fda_510k","2026-Q4","Новый 510(k): ультразвук + AI","Embedded, on-device AI, companion app",82,FDA_K.format("Rivanna+Medical")),
 ("Ceribell","HLT-1","США","mid","fda_510k","2026-Q4","Новый 510(k) на программное устройство (ЭЭГ)","Signal AI + устройство: пайплайны данных, кибер",82,FDA_K.format("Ceribell")),
 ("Paragonix Technologies","HLT-1","США","startup","fda_recall","2026-H2","Software-отзыв устройства","Усилить embedded / QA 1–2 инженерами",80,FDA_R.format("Paragonix")),
 ("Kent Imaging","HLT-1","Канада","startup","fda_recall","2026-H2","Software-отзыв устройства визуализации","Gap review, imaging pipeline",80,FDA_R.format("KENT+IMAGING")),
 ("A2z Radiology AI","HLT-1","США","startup","fda_510k","2026-Q4","Новый 510(k) по радиологии",POST,80,FDA_K.format("A2z+Radiology")),
 ("BunkerHill Health","HLT-1","США","startup","fda_510k","2026-Q4","Новый 510(k) по радиологии",POST,80,FDA_K.format("BunkerHill")),
 ("Cascination","HLT-1","Швейцария","startup","fda_510k","2026-Q4","Новый 510(k): хирургическая навигация","Embedded / Qt UI, кибер-документация",80,FDA_K.format("Cascination")),
 ("Peek Health","HLT-1","Португалия","startup","fda_510k","2026-Q4","Новый 510(k) по радиологии","Иберия: усиление команды, валидация AI",80,FDA_K.format("Peek+Health")),
 ("Monebo Technologies","HLT-1","США","startup","fda_510k","2026-Q4","Новый 510(k): анализ ЭКГ","ECG AI: партнёрский кейс AI Cardiac Diagnostics",80,FDA_K.format("Monebo")),
 ("Accuray","HLT-1","США","mid","fda_recall","2026-H2","2 отзыва «Software design»","Софт радиотерапии: gap review, QA",78,FDA_R.format("Accuray")),
 ("Midmark","HLT-1","США","mid","fda_recall","2026-H2","2 отзыва «Software design»","Firmware и кибер-документация",78,FDA_R.format("Midmark")),
 ("PTW Freiburg","HLT-1","Германия","mid","fda_recall","2026-H2","Software-отзыв (дозиметрия)","Desktop-софт + устройства: модернизация",78,FDA_R.format("PTW")),
 ("Medis Medical Imaging","HLT-1","Нидерланды","mid","fda_510k","2026-Q4","Новый 510(k): кардио-визуализация","Модернизация, облако, AI-модули",78,FDA_K.format("Medis+Medical")),
 ("Vista AI","HLT-1","США","startup","fda_510k","2026-Q4","Новый 510(k): AI для MRI",POST,78,FDA_K.format("Vista+AI")),
 ("AIRS Medical","HLT-1","Южная Корея","startup","fda_510k","2026-Q4","Новый 510(k): AI для MRI","Выход в США: интеграции, порталы",76,FDA_K.format("Airs+Medical")),
 ("Omniscient Neurotechnology","HLT-1","Австралия","startup","fda_510k","2026-Q4","Новый 510(k): нейровизуализация","SaaS для клиник США: облако, HIPAA",76,FDA_K.format("Omniscient")),
 ("Aventusoft","HLT-1","США","startup","fda_510k","2026-Q4","Новый 510(k) на программное устройство","Companion app, удалённый мониторинг",76,FDA_K.format("Aventusoft")),
 ("Nihon Kohden America","HLT-1","США","enterprise","fda_recall","2026-09-08","Отзыв CNS-6200 Central Nurse Station","Кибер-аудит, тест-автоматизация",70,FDA_R.format("Nihon+Kohden")),
 ("Qure.ai","HLT-1","Индия","mid","fda_510k","2026-Q4","Новый 510(k) по радиологии","Валидационный пакет как сервис",70,FDA_K.format("Qure.ai")),
 ("Beckman Coulter","HLT-1","США","enterprise","fda_recall","2026-09-02","7 software-отзывов (анализаторы DxC)","Staff augmentation в линейку анализаторов",64,FDA_R.format("Beckman+Coulter")),
 ("Philips North America","HLT-1","США / Нидерланды","enterprise","fda_recall","2026-H2","31 software-отзыв за полгода","Только через продуктовую линию или партнёра (Jabil)",58,FDA_R.format("Philips")),
 ("Boltz","HLT-3","Великобритания","startup","funding","2026-11-18","Series A $110M (лид Bessemer)","Data platform, порталы для pharma, усиление инженерии",86,"https://letsdatascience.com/news/boltz-raises-110m-series-a-led-by-bessemer-for-ai-drug-disco-b9c12513"),
 ("Tesorai","HLT-3","США","startup","funding","2026-11-18","Seed $5.3M: обработка сырых лабораторных данных для AI","Scientific data platforms, пайплайны",84,"https://dealroom.co/news/174001-tesorai-raises-5-3m-to-make-raw-lab-data-searchable-for-ai-research/"),
 ("Leash Biosciences","HLT-3","","startup","funding","2026-11-24","$11M на среды обучения научного AI","Хранилище, пайплайны, workflow automation",80,"https://hpcwire.com/off-the-wire/leash-biosciences-raises-11m-to-build-training-environments-for-scientific-ai"),
 ("Mithrl","HLT-3","США","startup","funding","2026-09-15","Series A $20M: AI-инфраструктура для biopharma","Data engineering и интеграции",74,"https://dealroom.co/news/150883-mithrl-raises-20m-series-a-for-biopharma-ai-infrastructure/"),
 ("Aureka Biotechnologies","HLT-3","США","startup","funding","2026","Series B $100M","Workflow automation с reviewer-in-the-loop",74,"https://www.dealstreetasia.com/stories/aureka-series-b-granite-asia-491777"),
 ("Xellar Biosystems","HLT-3","","startup","funding","2026","Series A / A+ $50M","Multi-omics хранилище и пайплайны",72,"https://www.citybiz.co/?p=868056"),
 ("I-care","IND-1","Бельгия","mid","product","2026-11","Запуск Wi-care 300: беспроводной condition monitoring + AI","Predictive maintenance + CRA review нового устройства",82,"https://www.webull.com/news/15978967924302848"),
 ("HMS Networks","IND-1","Швеция","enterprise","product","2026-11-23","Запуск платформы Anybus ONE (SoM со встроенной безопасностью)","Embedded-специалисты на портирование и тесты, CRA",66,"https://timestech.in/hms-networks-launches-anybus-one-for-unified-industrial-connectivity/"),
 ("ABB (Intelleqt)","IND-1","Швейцария","enterprise","product","2026","Интеллектуальный двигатель с edge, широкий запуск в 2027","Данные с двигателей в Databricks, embedded",60,"https://themachinemaker.com/?p=116704"),
 ("Sanctuary Wealth","FIN-1","США","mid","platform","2026","Был на Wove; BNY Pershing расформировывает платформу","Аудит стека перед заменой; кейс Cache Invest",84,"https://www.wealthmanagement.com/ria-news/bny-pershing-revamping-wove-wealth-platform"),
 ("Steward Partners","FIN-1","США","mid","platform","2026","Был на Wove; BNY Pershing расформировывает платформу","Аудит стека перед заменой; кейс Cache Invest",84,"https://www.wealthmanagement.com/ria-news/bny-pershing-revamping-wove-wealth-platform"),
 ("TIAA","FIN-1","США","enterprise","platform","2026","Публично внедрял Wove, который сворачивают","Health Check и план миграции без простоя",72,"https://www.wealthmanagement.com/ria-news/bny-pershing-revamping-wove-wealth-platform"),
 ("Civic Financial","FIN-1","США","startup","platform","2026-07-23","Переносит $1B и техстек на Altruist","Данные, отчётность, интеграции вокруг нового кастодиана",70,"https://www.investmentnews.com/goria/technology/altruist-secures-exclusive-partnership-with-1b-breakaway-advisory-firm-in-boston/267525"),
 ("Evelyn Partners","FIN-1","Великобритания","enterprise","platform","2026","£65bn: команда на единую платформу (Xplan + Aladdin)","Governed data layer, отчётность",70,"https://citywire.com/wealth-manager/news/evelyn-to-migrate-109-wms-to-xplan-as-herculian-tech-battle-nears-end/a2475152"),
 ("Holistic Planning","FIN-1","США","startup","platform","2026-06","Altruist основным кастодианом, ~$450M","Миграция кастодиана: данные, отчётность",66,"https://www.investmentnews.com/goria/technology/altruist-secures-exclusive-partnership-with-1b-breakaway-advisory-firm-in-boston/267525"),
 ("RBC Wealth Management U.S.","FIN-1","США","enterprise","platform","2026","Выбрал платформу Broadridge","Интеграции и порталы советников вокруг нового ядра",62,"https://a-teaminsight.com/rbc-wealth-management-us-selects-broadridge-platform-for-technology-transformation/?brand=ati"),
 ("adesso Ventures","PRT","Германия","mid","funding","2026-11","IT-группа adesso запустила Fund II на €26M","IT-группа с фондом: white-label команды и портфель",80,"https://privateequitylist.com/intelligence/md/new-funds-week-2026-11-23"),
 ("redalpine","PRT","Швейцария","mid","funding","2026-11-10","Закрыт фонд RAC VIII на $250M, ~20 европейских стартапов","Партнёрство: команды для портфеля после раундов",76,"https://hackernoon.com/redalpine-closes-oversubscribed-$250m-fund-to-back-the-science-defining-the-next-decade"),
 ("Hatteras Venture Partners","PRT","США","mid","funding","2026-10","Фонд $200M: биофарма, медустройства, digital health","Портфель healthtech: команды и FDA-кибер",74,"https://www.everythingstartups.com/new-vc-funds?9f922a0b_page=2"),
 ("Norwest","PRT","США","enterprise","funding","2026-11-12","Закрыт Norwest 18 на $4B: AI, healthcare, финансовая инфраструктура","Портфель в наших вертикалях: программа партнёрства",68,"https://yourstory.com/2026/11/norwest-closes-4b-fund-to-back-ai-healthcare-and-financial-infra"),
]

items = []
for c, icp, country, size, sig, date, detail, angle, score, url in rows:
    items.append({"id": "cur:" + re.sub(r"[^a-z0-9]+", "-", c.lower()).strip("-"), "company": c, "seg": SEG[icp],
                  "icp": icp, "country": country, "size": size, "signal": sig, "date": date, "detail": detail,
                  "angle": angle, "score": score, "url": url, "source": "research"})
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "curated.json")
json.dump({"updated": "2026-12-07 15:30 Madrid", "items": items}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(items), "items")
