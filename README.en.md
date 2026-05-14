<div align="center">

# google-map-voices

**Scrape Google Maps reviews, auto-classify, output ready-to-use customer voice intel**

[![Python](https://img.shields.io/badge/Python-3.8+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![SeleniumBase](https://img.shields.io/badge/SeleniumBase-UC%20Mode-43B02A)](https://github.com/seleniumbase/SeleniumBase)
[![License](https://img.shields.io/badge/License-MIT-D4A5A5)](LICENSE)
[![Claude Skill](https://img.shields.io/badge/Claude_Code-Skill-B8A9C9)](https://docs.claude.com/en/docs/claude-code)

[中文](README.md) | English

</div>

---

## What it does

Scrape Google Maps reviews → auto-classify → output intel you can paste directly into copy / brand audits.

**Good for**:

- Social media agencies, marketing consultants → recon before pitching a client
- Blog/SEO writers → harvest EEAT customer testimonials
- Store owners → see real reviews of your store or competitors
- Claude Code users → install as a Skill, auto-triggered

**Not for**:

- Commercial bulk scraping (use the paid Google Maps API)
- Automated review responses (this only scrapes + analyzes)

---

## Three-step quickstart

### 1. Install

```bash
git clone https://github.com/HelloRuru/google-map-voices.git
cd google-map-voices
pip install -r requirements.txt
```

First run will auto-download ChromeDriver (~30s). That's normal.

### 2. Scrape

```bash
python scraper.py "Pokemon Center Taipei" --sort all --max 60 -o reviews.json
```

You'll see:

```text
==================================================
 Summary: Pokemon Center Taipei
==================================================
  Total: 66 (58 with text)
  Star distribution:
    5 stars │ ████████████             34 (51.5%)
    4 stars │ ███                       8 (12.1%)
    3 stars │ █                         3 ( 4.5%)
    2 stars │                           1 ( 1.5%)
    1 stars │ ███████                  20 (30.3%)
  Sample avg: 3.53 stars
==================================================
```

### 3. Analyze

Feed `reviews.json` to Claude/GPT with "analyze using the format in references/analysis-guide.md" and you get:

- Positive quotes (six categories)
- EEAT-formatted testimonials (masked names + dates)
- Negative triage (real pain points / reverse quotes / noise)
- One-sentence key insight

See [references/analysis-guide.md](references/analysis-guide.md) for the full guide.

---

## Advanced usage

### Direct URL (more reliable)

```bash
python scraper.py --url "https://www.google.com/maps/place/..."
```

### Negative reviews only

```bash
python scraper.py "store name" --sort lowest --max 30
```

### Debug with visible browser

```bash
python scraper.py "store name" --show
```

### Sort modes

| Mode | Description | When to use |
| :--- | :--- | :--- |
| `newest` | Newest first | Recent voices |
| `relevant` | Most relevant (Google default) | General recon |
| `highest` | Highest rated | Hunt for positive quotes |
| `lowest` | Lowest rated | Hunt for pain points |
| `all` | Four sorts merged + deduped (**recommended**) | Maximize sample |

---

## Install as Claude Code Skill

```bash
git clone https://github.com/HelloRuru/google-map-voices.git \
  ~/.claude/skills/google-map-voices
```

Triggers on phrases like "scrape reviews", "open reviews", "review analysis".

---

## Limitations

- Single sort returns 20-30 reviews max; `--sort all` pulls 60-80
- Best-effort scraping; Google may change selectors anytime
- Single-sort run: ~1 min. `--sort all`: ~3-4 min
- Does not bypass login walls; public data only

---

## License

MIT — see [LICENSE](LICENSE)

---

<div align="center">

Made with 🐰 by [HelloRuru](https://helloruru.com)

</div>
