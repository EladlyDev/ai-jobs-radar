# AI Jobs Radar

Open jobs at 220+ AI and tech companies (OpenAI, Anthropic, Perplexity, ElevenLabs, Stripe, Databricks and more), read every day from their own careers pages:
**https://eladlydev.github.io/ai-jobs-radar/**

- One page per company with every open role, team, location and salary range where published
- [New this week](https://eladlydev.github.io/ai-jobs-radar/new/) and [remote](https://eladlydev.github.io/ai-jobs-radar/remote/) pages
- RSS feed on every page (`feed.xml`)

## How it works

`build.py` runs the [Career Site Jobs Monitor](https://apify.com/eladlydev/career-site-jobs-monitor) Actor on Apify once for all companies, then writes plain HTML into `docs/`, which GitHub Pages serves. Standard library only.

```bash
APIFY_TOKEN=... python3 build.py
```

To track a different set of companies, or to get an alert the moment a job is posted, run the Actor yourself: it reads Greenhouse, Lever, Ashby, Workday, Workable, SmartRecruiters, Recruitee, Teamtailor and Breezy career pages.

Independent project, not affiliated with the companies listed. Every job links to the company's own page.
