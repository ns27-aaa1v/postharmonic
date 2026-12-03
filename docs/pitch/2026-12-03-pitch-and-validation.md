# Pitch plan and validation outreach

Written 3 December 2026 for the NS27 Arctic Express pitch (round 1 at 18:15: 1:30 pitch and demo, then 1:30 Q&A).

## What Quadrillion pitched, and what to borrow

Source: [AngelsRound on Quadrillion](https://www.angelsround.com/p/quadrillion), 21 January 2026. Funding figures disagree between sources ($7M seed on AngelsRound, about $18M on a jobs listing); quote neither as fact on stage. Say "Quadrillion raised a seed round from Conviction and Audacious" if you mention it at all.

Their story, in five beats:

1. **A sharp wedge.** "Research productivity lags software engineering in AI adoption." AI coding tools are built for engineers in VS Code; researchers live in Jupyter.
2. **One painful number.** "At elite quant firms most engineers use AI coding tools, but fewer than 10% of researchers do."
3. **Founder–market fit.** Ex-Hudson River Trading and Google Research, 2,000+ citations.
4. **Distribution over models.** "The core insight is distribution, not model performance": live inside the tool researchers already use.
5. **A buyer and a revenue engine.** Quant firms and research teams; enterprise seats plus usage-based expansion.

The reviewer's bear case is the gift for us: "requires trust in autonomous experimentation" and "no disclosed revenue".

Others in the space: [Autoscience](https://www.businesswire.com/news/home/20260318760407/en) raised a $14M seed in March 2026 for an automated ML research lab sold as a managed service.

## Our position against them

| | Quadrillion | Autoscience | postharmonic |
|---|---|---|---|
| Buyer | Quant firms, enterprise research teams | Enterprises, as a managed service | Anyone with a question and no lab |
| Where it runs | Inside your Jupyter, on your compute | Their lab | Our VM and GPU, nothing to set up |
| Pricing | Seats plus usage | Services contract | Free map and plan, then pay per GPU minute |
| Trust | "Trust the agent" | "Trust our lab" | Price before you pay, a hard GPU cap, sources and a baseline for every verdict |

**The line:** "Quadrillion gives quant researchers an AI researcher inside Jupyter. We give one to everyone else, and you only pay for the GPU minutes it used."

## The 90 seconds

| Time | Say | Show |
|---|---|---|
| 0:00–0:15 | "Maya is an ML engineer at a 5-person startup. She wants to know if LoRA rank matters for her model. Today that's two days of reading papers and renting a GPU." | Landing hero |
| 0:15–0:35 | "She types the question. In 20 seconds postharmonic shows what's already known, every claim with a source." | Live: ask, sources stream in (Keenable) |
| 0:35–0:50 | "It proposes experiments with a price: €2.40. Mapping is free. She approves." | Plan with the price; the 402 opens CREEM checkout |
| 0:50–1:15 | "Claude Code runs it on a real H100. Seven minutes later: rank 8 beats the base model; rank 64 is no better. She paid for 7 GPU minutes, not a month." | Golden run: verdicts, chart, ledger with the released hold |
| 1:15–1:30 | "And it keeps watching. When a new paper lands, she gets a follow-up. Research that doesn't stop when you close the tab." | Monitor hit, "Start follow-up" |

Hit every judging criterion out loud once: **it runs** (live), **Keenable and CREEM are the spine** (map, monitors, checkout, credits), **pricing** (2.3× margin per GPU minute; free map and plan for conversion), **creativity** (pay-per-experiment research), **demo**.

## Q&A answers to rehearse

- **"Why would I trust the result?"** Every verdict is compared with a baseline, cites the map, and can be "inconclusive". The agent can't overspend: `ph gpu` enforces the budget, not the model.
- **"Who pays?"** Small ML teams and independent researchers who can't justify a lab. Next: research teams buying credit packs in bulk.
- **"How is this different from Quadrillion?"** They sell seats to quant firms and run on your machines. We sell results per GPU minute to people with no machines.
- **"Unit economics?"** An H100 minute costs us about €0.085; we charge 2 credits (€0.20). Map and plan are free and cheap: Verda Inference plus Keenable calls.
- **"What breaks at scale?"** One warm GPU today; production boots a GPU per run and queues jobs.
- **"Why now?"** Agents can now write and run real training code; GPU minutes are cheap; search APIs return clean, sourced text.

## Validation outreach

**There are 6 hours left.** Cold email will rarely come back today, so do both:

1. **In the room, today (most likely to give you a quote):** sponsor engineers from Keenable, CREEM, Verda, Boat and White Circle (Halo); mentors; and other teams doing ML. Ask for 3 minutes, use the script below, and ask in writing whether you may quote them by name and title.
2. **Cold outreach, for this week:** the people below, through public channels only (LinkedIn, X, company contact forms). Do not scrape personal emails or phone numbers.

Only say "we asked the CTO of X" if that person actually answered, and only quote them with their written permission.

### Who to contact

Founders and technical leads at companies whose users have this problem. Roles as publicly known on 3 December 2026; check each on LinkedIn before writing.

| Person | Role | Why them |
|---|---|---|
| Julien Chaumond | Co-founder and CTO, Hugging Face | Hosts the models and datasets people fine-tune; sees who lacks compute |
| Thomas Wolf | Co-founder and Chief Science Officer, Hugging Face | Open research and reproducibility advocate |
| Timothée Lacroix | Co-founder and CTO, Mistral AI | European frontier lab; customers fine-tune small models |
| Guillaume Lample | Co-founder and Chief Scientist, Mistral AI | Same, from the research side |
| Erik Bernhardsson | Founder and CEO, Modal | Serverless GPUs for exactly these short jobs |
| William Falcon | Founder and CEO, Lightning AI | Training tooling for researchers without infrastructure teams |
| Daniel Han | Co-founder, Unsloth | Runs the most-used fast fine-tuning library; his community is your user |
| Wing Lian | Creator of Axolotl | Fine-tuning framework; knows what people get wrong |
| Sam Rodriques | CEO, FutureHouse | Builds AI scientists; can judge the "autonomous research" claim |
| David Ha | Co-founder and CEO, Sakana AI | Behind the AI Scientist work; credible critic |
| Ethan Chi | Founder, Quadrillion | Closest company; ask what researchers actually need, not about his product |
| Sasha Rush | Associate professor, Cornell; works with Hugging Face | Academic researcher with limited compute, very public |

Users matter more than CTOs for validating the problem: PhD students and postdocs at European universities, ML engineers at seed-stage startups, and Kaggle competitors. Find them in the Hugging Face, EleutherAI and Unsloth Discords and on r/LocalLLaMA.

### Message (keep it under 80 words)

> Subject: 2 questions on running ML experiments without a lab
>
> Hi {name}, we're building postharmonic at the NS27 hackathon: you ask an ML research question, see what's known with sources, approve a priced plan (e.g. €2.40), and an agent runs the experiments on an H100. Two questions: when someone in your world wants to test an idea like "does LoRA rank matter here?", what stops them today? And would paying per GPU minute for a finished, cited answer be useful? A one-line reply helps a lot. Thank you!

### Call script (ask about their past, not about your idea)

1. "Tell me about the last time you or your team wanted to test an ML idea but didn't. What happened?"
2. "What did it cost you in time or money the last time you did run one?"
3. "How do you decide whether a paper's result applies to your model?"
4. Only now show the 30-second demo. "What would make you not trust this result?"
5. "Would you pay for this per experiment? What would make €5 a no-brainer?"
6. "May we quote you by name and title in our pitch today?"

Write down exact words. One real quote with a name and title beats ten opinions.

## Prompt for finding people to contact today

Paste this into a research assistant with web search (for example Claude with research turned on):

> I am validating a product at a hackathon today, 3 December 2026. postharmonic lets someone without a lab run ML research: they ask a question (for example "does LoRA rank change how well a 0.6B model learns a classification task?"), it maps what is already known with sources, proposes priced GPU experiments, and an AI agent runs them on an H100. They pay per GPU minute.
>
> Find 25 people I could reach today by email, LinkedIn or X who would have a sharp opinion on whether this is useful. Mix:
> - 8 research scientists or research engineers at AI labs (Google DeepMind, Anthropic, OpenAI, Meta FAIR, Mistral, Hugging Face, Cohere, AI2, Sakana, FutureHouse), prioritising people who post publicly about fine-tuning, evals or automating research.
> - 6 founders or technical leads of companies building AI research agents or ML tooling (Autoscience, Quadrillion, Modal, Lightning AI, Unsloth, Axolotl, Weights & Biases, Prime Intellect).
> - 6 academics with small compute budgets who work on efficient fine-tuning or reproducibility, ideally in Europe.
> - 5 independent ML researchers or engineers with an active public presence who fine-tune small models.
>
> For each person give: name, current role and organisation (checked against a source dated 2026), why they fit in one line, one recent public post or paper of theirs I could mention, and the public channel to reach them (their X handle, LinkedIn URL, or a contact address they publish themselves for this purpose). Do not guess or construct email addresses, and skip anyone whose only contact route is private. Rank them by how likely they are to reply within a few hours, and mark anyone who is in Helsinki or at NS27 Arctic Express this week.
