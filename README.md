# Močiutė sakė: video kėlimas

- `queue.json`: suplanuoti įrašai. Instagram'ą kelia GitHub Actions (`.github/workflows/instagram.yml`) kas ~15 min. TikTok planuojamas per Metricool, kuris video pasiima iš `videos/` per raw.githubusercontent.com nuorodą.
- `IG_ACCESS_TOKEN` laikomas GitHub Secrets, o ne faile.
- Įrašus prideda `tools/planuoti.py` iš pagrindinio projekto, tik gavus savininko OK.
