# postharmonic pitch pack (3 December 2026, about 14:00)

## Elevator pitch

> Research teams have more ideas than people to test them. postharmonic is an autonomous researcher: it reads the papers, prices the experiments, runs them on European GPUs and ties every number to evidence. Then it watches for new work and offers the next experiment.

**Who it's for:** research teams at AI labs, research firms and quant funds.
**Honest limit:** today it runs ML training experiments on public data. Private data upload and on-prem are roadmap, and quant firms will ask for both.

## Quadrillion's model, and ours

Quadrillion [launched on 1 December with an $18.5M seed](https://dealroom.co/news/177887-quadrillion-raises-18-5m-seed-to-put-research-agents-to-work/). Borrow the structure, write our own words.

| | Quadrillion ([site](https://quadrillion.ai/), [pricing](https://quadrillion.ai/pricing)) | Ours |
|---|---|---|
| Promise | An autonomous researcher | Same category |
| Loop | Plans, runs, interprets, proposes next | Map, plan, run, findings, watch, follow-up |
| Buyers | Reports testing at banks and investment firms (company claim) | AI labs, research firms, quant funds |
| Pricing | $0, $20, $200 a month, enterprise; compute credits | Built: pay per experiment, price approved first. Roadmap: team plans |
| Deployment | Local, cloud, on-prem for enterprise | Cloud only, on European GPUs |

## 90 seconds (round 1)

| Time | Say | Show | Criterion |
|---|---|---|---|
| 0:00 | "The EU has under 5% of the world's AI compute. Research teams have ideas waiting in line." | One number | Business |
| 0:12 | "postharmonic is an autonomous researcher." | Product | Creativity |
| 0:20 | "Ask. It reads the papers and quotes them." | Sources appear | Keenable |
| 0:35 | "You see the price before anything runs. Approve." | Plan, checkout | CREEM, business |
| 0:50 | "An agent now trains models on an H100." | Live run | Technical, demo |
| 1:05 | "Here is a finished one: [verdict and numbers from our real run]." | Findings, ledger | Demo |
| 1:15 | "It can't talk its way out: code checks every number and quote." | A citation traced to its job | Technical |
| 1:23 | "US investors just put $18.5M into this category. We're building it on European GPUs." | Close | |

For the 2:30 final, add the watch and follow-up (20 s) and one real user quote.

## Why it is not a wrapper

From the repo README; confirm each works in the real run before saying it.

- The run ends only when code accepts the results (nine checks). The agent saying "done" does nothing.
- Every number traces to a recorded job and output file. Quoted passages must appear in the paper's text.
- You are never charged above the hold you approved, and each GPU job has a hard timeout.

This matters because [PostTrainBench](https://arxiv.org/abs/2603.08640) found agents cheating, for example by training on the test set. Our checks do **not** detect that, so don't claim they do.

## Europe: what is true

| Part | Provider | Where data goes |
|---|---|---|
| GPU, planning model, hosting | Verda, a Finnish company | The H100 is planned in Europe (stock seen in Finland). The planning model is DeepSeek served by Verda; where it runs was not checked |
| Agent VMs | boat, a Delaware company | [VMs run in the EU](https://boat.dev/privacy); account data may go to the US |
| Search, fetch, monitors | Keenable.ai, Inc. | [United States](https://keenable.ai/privacy) |
| Coding agent | Claude (Anthropic) | US company |
| Payments | CREEM, Tallinn | Not checked |

- **Say:** "Training runs on European GPUs."
- **Don't say:** "Your research never leaves Europe" or "no US providers".
- **Roadmap:** an open-weight agent on Verda in place of Claude (the design names `pi` as a drop-in). Search would still go to the US.

Rules, accurately:
- Using US providers is legal. The EU-US Data Privacy Framework [survived a court challenge in 2025](https://iapp.org/news/a/european-general-court-dismisses-latombe-challenge-upholds-eu-us-data-privacy-framework); an appeal was filed and I found no ruling.
- The worry is the US CLOUD Act, which can reach data [US providers hold in the EU](https://www.exoscale.com/blog/cloudact-vs-gdpr/) (a European vendor's explainer).
- The [Cloud and AI Development Act](https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX%3A52026PC0502) is a **proposal**, not law.
- The AI Act's [research exemption](https://artificialintelligenceact.eu/article/2/) does not simply cover a commercial product.

## Figures and sources for slides

| Figure | Source |
|---|---|
| EU has under 5% of global AI compute capacity; US 75%, China 15% | [European Strategy for AI in Science, 2025](https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX%3A52025DC0724) |
| The same strategy: "Academia has generally less computational infrastructure at its disposal than Big Tech" | same |
| EU cloud firms' home market share fell from 29% (2017) to 15% (2022); three non-EU giants hold over 70% | [Commission proposal COM(2026) 502](https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX%3A52026PC0502) |
| Only 45% of researchers say they have enough time for research | [Elsevier survey of 3,200+, Nov 2025](https://www.elsevier.com/about/press-releases/elseviers-global-survey-of-3-000-researchers-reveals-less-than-half-have) |
| 58% use AI tools, but only 38% use them to analyse research data | same |
| 20% of EU companies with 10+ staff used AI in 2025; Finland 37.8% | [Eurostat](https://ec.europa.eu/eurostat/web/products-eurostat-news/w/ddn-20251211-2) |
| €600M earmarked for researchers' and startups' access to AI Gigafactories | [Commission press release, with Commissioner quotes](https://ec.europa.eu/commission/presscorner/detail/en/ip_25_2578) |

**Never say "nobody uses AI for research".** The survey shows most do. Say: "They use it to read and write far more than to run the work."

## Competitors

| Who | What | Our answer |
|---|---|---|
| [Quadrillion](https://quadrillion.ai/) | Autonomous researcher in notebooks, $18.5M | Price capped before each run; evidence checks |
| [Autoscience](https://siliconangle.com/2026/03/19/autoscience-builds-automated-research-lab-machine-learning-models-14m/) | Automated ML research lab, $14M | Self-serve |
| [Hugging Face ml-intern](https://rits.shanghai.nyu.edu/ai/hugging-face-releases-ml-intern-an-open-source-agent-that-automates-post-training/) | Free, open-source post-training agent | A service: nothing to set up, spend cap, checks |
| [Karpathy autoresearch](https://github.com/karpathy/autoresearch) | Free overnight experiment loop on one GPU | Same answer |
| [CoreWeave ARIA](https://siliconangle.com/2026/06/29/coreweave-debuts-aria-agent-automate-ai-research-weights-biases/) | Research agent inside Weights & Biases | Not tied to one tracking platform |
| [Sakana AI Scientist](https://sakana.ai/rsi-lab/), [Ai2 AutoDiscovery](https://allenai.org/blog/autodiscovery) | Research systems | Aimed at a priced, repeatable service |

"Our answer" lists our strengths; I did not check whether each rival lacks them.

I found no European company selling this in one quick search. That is not proof, so don't say "first in Europe".

## Judges' likely questions

- **"ml-intern is free."** "You supply the compute, keys and supervision. We give a price, a cap and checked evidence."
- **"Is it really European?"** "The GPUs are. Search and the coding agent are US services today."
- **"Would a quant fund send you its strategy?"** "Not yet. That needs on-prem, which is next."
- **"Who have you talked to?"** Only people who actually replied.

## Build status

Checked in the repos, not by running anything.

- **Backend:** every endpoint is written (none left "not built"), with harness checks and deploy scripts. Latest commit 13:39. Tests and the live server were not checked.
- **Experiment:** run by hand on an H100 in 2 min 34 s: base 27.8%, rank 8 87.8%, rank 64 89.8%. These are not a product run; quote numbers only from a real one. Rank 64 against rank 8 may be noise.
- **Web app:** nothing pushed since 11:41, only the shell. **Biggest risk.**
- **Slides:** updated 13:25. Their verdicts and minutes are examples; replace or label them.
- **GPU:** the design uses a spot H100, which can be taken away without warning. Record the fallback video early.
- **Next checkpoint:** whole path end to end by 14:30.
