# Signal Radar

Радар покупательских сигналов по матрице CHI: FinTech, HealthTech, Industrial и партнёры для аутстаффа.

- `index.html` — одностраничный сайт (GitHub Pages).
- `data/curated.json` — лиды из исследования Claude (обновляется ежедневно).
- `data/auto.json` — автосбор GitHub Actions каждые 4 часа: openFDA, CISA ICS, ClinicalTrials.gov, NIH RePORTER, SEC EDGAR Form D, TED, GDELT.
- `scripts/collect.py` — сборщик (только стандартная библиотека Python).

Запуск вручную: вкладка Actions → «Collect signals and deploy» → Run workflow.
Для SEC желательно задать переменную репозитория `SEC_UA` (имя и e-mail контакта).
