# Evidence: Europe's researchers and startups struggle to get and use GPU compute

Prepared 3 December 2026 for the postharmonic pitch. Our claim: *we let people use frontier ML without the hassle of getting and setting up GPUs.* Each line below says what the source shows, how strong it is, and where it comes from. Quotes are verbatim; everything else is paraphrase.

## The short version for a slide

- **The EU itself treats compute access as a problem worth tens of billions.** €10 billion for supercomputing and AI Factories (2021-2027), 19 AI Factories and 13 Antennas set up with priority access for startups and SMEs, up to €10 billion more for AI Gigafactories. (European Commission)
- **But access is not the same as usable.** In Interface's July 2026 study of Poland's AI Factory ecosystem, 7 of 10 respondents name compute cost as an important constraint, 5 of 10 name bureaucracy in getting public compute in time, and 5 of 10 prefer managed environments over raw machine access. (Interface)
- **Researchers hit the wall too.** 57.4% of 312 NLP researchers surveyed (40% from Europe and the Middle East) were unable to run experiments for lack of compute. (Lee et al.)
- **Demand is growing fast.** AI use in EU enterprises went from 13.5% in 2024 to 20.0% in 2025. (Eurostat)

One sentence that holds up: *Europe is building public GPU capacity with priority for startups, but startups say the hard part is cost, paperwork and running it; postharmonic turns a question into a run on that capacity without any of it.*

## 1. The EU is paying to fix compute access (strong, official)

- European Commission, *AI Factories* (page updated 25 Nov 2026): "Currently, 19 AI Factories and 13 Antennas" are being set up; investment in supercomputing and AI Factories "will reach €10 billion" over 2021-2027 through EuroHPC; AI Gigafactories "supported by up to €10 billion in EU and national funding". The factories prioritise "access for AI startups and SMEs". https://digital-strategy.ec.europa.eu/en/policies/ai-factories
- European Commission, *AI Continent Action Plan Q&A* (plan adopted 9 April 2025, COM(2025) 165): InvestAI aims "to mobilise €200 billion for investment in AI", including "€20 billion investments to establish AI Gigafactories"; the Cloud and AI Development Act "aims to at least triple the EU's data centre capacity in the next 5-7 years". https://digital-strategy.ec.europa.eu/en/faqs/ai-continent-action-plan-qa
- EuroHPC JU, *AI Factories access modes*: free "Playground" access for new users within two working days, and "Fast Lane" access for SMEs and startups. Free for AI SMEs and startups for innovation. https://eurohpc-ju.europa.eu/ai-factories/ai-factories-access-modes_en

Why it matters for us: the capacity exists and is free or subsidised for our users. What's missing is the layer that turns a research question into jobs on it.

## 2. Europe starts behind on compute (strong, think tanks; numbers vary by method)

- Bruegel, *Catch-up with the US or prosper below the tech frontier?* (Bertin Martens, Policy Brief 25/2024, 21 Oct 2024): the EuroHPC supercomputers have "no more than a few thousand Nvidia graphics processing units (GPUs)"; the network "is not up to the task of delivering a state-of-the-art AI computing infrastructure for commercial use". It also argues that below-frontier applications need far less compute, which is exactly the fine-tuning and evaluation work postharmonic runs. https://www.bruegel.org/policy-brief/catch-us-or-prosper-below-tech-frontier-eu-artificial-intelligence-strategy
- Dealroom, *Europe's difficult choices on AI* (secondary, citing the Draghi report): the EU has under 5% of world AI compute against about 75% for the US. *Use with care: a different source (Tony Blair Institute) frames it as the US having 17 times Europe's capacity; the metrics differ.* https://dealroom.co/news/other-8ect89-europes-difficult-choices-on-ai/
- Draghi report recommendations (via Open Future): open the EuroHPC network to AI startups and SMEs and add AI-focused compute, cloud and storage. https://openfuture.eu/blog/draghi_rewriting_or_repeating_eu_tech_history/

## 3. The friction is cost, paperwork and running it (strongest for our moat)

- Interface, *Making Public Compute Work for Applied AI Startups: A Deep Dive Into Poland's AI Factory Ecosystem* (Jan Króliński, Dr Nicole Lemke, 1 July 2026; 10 semi-structured interviews: one AI Factory host, five applied AI startups, four ecosystem enablers):
  - "All interviewed AI startups across markets, and 7 out of 10 of all respondents, name the cost of compute as an important constraint"
  - "5 out of 10 respondents pointed towards the potential bureaucracy around accessing public compute in a timely manner as an important barrier"
  - "5 out of 10 prefer managed HPC environments over raw machine access."
  - "4 out of 10 name portability and cloud-switching as a hard operational requirement"
  - A startup on why it left data-centre services: "we ultimately ended up buying our own machines and hosting on-premise for two reasons: cost, which is the primary factor"
  - A startup on grants: "the process has to be light enough that I submit now and within two, three, four weeks at most I have a decision"
  - https://www.interface-eu.org/publications/public-compute-applied-ai-startups
  - *Caveat: 10 interviews in one country; strong as qualitative evidence, not a statistic for all of Europe.*
- Interface, *European AI Competitiveness Beyond Frontier Models* (Dr Nicole Lemke, 14 May 2026; dataset of 24,468 AI startups): "for many AI startups the cost of compute infrastructure is an inhibiting factor in developing advanced AI models". https://www.interface-eu.org/publications/european-ai-competitiveness-beyond-frontier-models
- ENCCS (Sweden's EuroHPC competence centre): applying for EuroHPC access "can be tricky", which is why national competence centres exist to help write applications. https://enccs.se/tag/apply/
- Techzine, *European AI start-ups need guidance on how to use supercomputers* (secondary news; underlying data not seen): start-ups lack the knowledge to harness a supercomputer's capabilities. https://www.techzine.eu/news/infrastructure/114561/european-ai-start-ups-need-guidance-on-how-to-use-supercomputers

## 4. Researchers can't run the experiments they want (medium: older survey, Europe mixed with Middle East)

- Lee, Puerto, van Aken, Arase, Forde, Derczynski, Rücklé, Gurevych, Schwartz, Strubell, Dodge, *Surveying (Dis)Parities and Concerns of Compute Hungry NLP Research* (arXiv 2306.16900, 2023; survey of 312 researchers run July 2021, 40.4% from Europe and the Middle East): "57.4% of our participants were unable to run experiments due to the lack of computational resources"; "87.8% of our survey participants have access to less than 10% of the total number of GPUs." https://arxiv.org/abs/2306.16900

## 5. Demand from companies, and the skills gap (medium)

- Eurostat, *20% of EU enterprises use AI technologies* (11 Dec 2025): "In 2025, 20.0% of EU enterprises with 10 or more employees used artificial intelligence (AI) technologies", up from 13.5% in 2024. https://ec.europa.eu/eurostat/web/products-eurostat-news/w/ddn-20251211-2
- Lack of expertise as the top barrier (*secondary; check Eurostat's isoc_eb_ai table before quoting*): among EU enterprises that considered AI, about 71% cited a lack of relevant expertise in 2024 (BCCI analysis of Eurostat data); in the Netherlands, 74.6% of firms that considered but didn't use AI gave "lack of experience" (CBS). https://ai.bcci.bg/en/news/why-companies-that-considered-ai-decided-against-it and https://www.cbs.nl/en-gb/news/2025/09/increasing-use-of-ai-by-business

## 6. Time lost to infrastructure (weak: old or vendor data, not Europe-specific)

- Algorithmia 2018 (523 data scientists and ML practitioners): teams spend less than 25% of their time training and iterating on models; the rest goes to infrastructure, deployment and engineering. https://adtmag.com/Articles/2018/10/17/Deploying-Maching-Learning-Challenges.aspx
- Civo 2023 (about 500 developers): 24% spend 11 to 20 hours a month configuring or setting up ML. https://www.civo.com/newsroom/machine-learning-techradar

## Counter-evidence a judge might raise, and the answer

- CSET, *The Main Resource is the Human* (April 2023, 400+ AI researchers): "Surveyed AI researchers are not primarily or exclusively constrained by compute access." https://cset.georgetown.edu/publication/the-main-resource-is-the-human/
- Sifted's survey of European AI startups puts talent, not compute, at the top of their concerns. https://sifted.eu/articles/talent-tops-european-ai-startups-concerns-as-funding-pressures-mount/
- **Answer:** both support the pitch. The scarce resource is the person who can turn a question into experiments and run them on a cluster. postharmonic does that person's job, on compute Europe is already paying for.

## Gaps

- No Europe-wide survey found that ranks "setting up GPUs" as the top barrier; the strongest direct evidence is Interface's 10-interview Polish study plus the EU's own framing.
- The Nature compute-gap survey that some articles cite could not be found; don't cite it.
- Stanford HAI's "1 to 8 GPUs per academic" figure comes from a search snippet; the page didn't load, so it's unverified.

## 7. Second round: bigger surveys and who the users are (added 3 Dec 2026)

### People want compute handed to them, not infrastructure to manage (strong numbers, global, enterprise)

- ClearML with the AI Infrastructure Alliance and FuriosaAI, *The State of AI Infrastructure at Scale 2024* (13 March 2024; sample size not on the summary page, reported elsewhere as about 1,000 companies; regions not broken out, results said to be consistent "across all company sizes and regions"):
  - "93% of survey respondents believe that their AI team productivity would substantially increase" if compute could be self-served easily by anyone who needed it.
  - "74% of respondents see value in having compute and scheduling functionality as part of a single, unified AI/ML platform"
  - "74% of respondents report feeling dissatisfied or only somewhat satisfied with their current scheduling tool."
  - The ability for practitioners to self-serve compute and manage job scheduling "hovers between 22-27%".
  - https://clear.ml/blog/the-state-of-ai-infrastructure-at-scale-2024
  - *Caveat: a vendor survey of companies, not of European researchers. Use it for the "people want a managed, self-serve setup" claim, not for Europe.*

### How many people in Europe do this work (official or named sources)

- **About 325,000 AI professionals in Europe**, the same as the US. Prosus and Dealroom, *State of AI in Europe: The Invisible Giant* (16 March 2026): "Europe has roughly 325,000 AI professionals - the same number as the United States." https://www.prosus.com/news-insights/2026/europe-is-ais-invisible-giant
- **About 10.45 million ICT specialists employed in the EU** (Eurostat, 2025 update; just over 10 million in 2024; the Digital Decade target is 20 million by 2030). https://ec.europa.eu/eurostat/statistics-explained/index.php?title=ICT_specialists_in_+employment
- **About 2.15 million researchers (full-time equivalent) in the EU in 2024**, all fields of science (Eurostat). https://ec.europa.eu/eurostat/statistics-explained/SEPDF/cache/1202.pdf

### How to put it on a slide without overclaiming

- Lead with the population, then the behaviour, without multiplying one by the other: *Europe has about 325,000 AI professionals. 93% of AI teams say self-serve compute would substantially raise their productivity. The EU is spending over €10 billion on compute, and the startups looking at it name cost, paperwork and running it as the barriers.*
- If a number of users is needed, size it bottom-up and say so: *1% of Europe's AI professionals is about 3,250 people*, which is a reachable early market for a research product.
- Don't apply the "5 out of 10" from Interface's 10 Polish interviews, or the 93% from a company survey, to all 2.15 million EU researchers: different populations, and most researchers don't do ML.

### Not usable (checked and dropped)

- "133,000 frontier AI researchers in Europe" (circulates from the same Dealroom report): the wording in coverage conflicts; the public pages only give the 325,000 figure.
- "10.9 million EU data professionals in 2025": a Commission projection not found on the current Commission pages.

## 8. The headline stats for the pitch (team decision: extrapolate, labelled as our estimate)

The team chose to apply the 5-in-10 share from Interface's Polish AI ecosystem interviews to European AI professionals. The inputs are sourced; the products of the multiplication are **our estimates** and should be called that on the slide.

### Inputs

| Input | Figure | Source |
|---|---|---|
| AI professionals in Europe | ~325,000 (2026) | Prosus and Dealroom, *State of AI in Europe*, 16 Mar 2026: "Europe has roughly 325,000 AI professionals" https://www.prosus.com/news-insights/2026/europe-is-ais-invisible-giant |
| Growth of the AI talent pool | +130% since 2016 globally (about 11% a year); UK +150% (about 12% a year) | OECD.AI analysis of LinkedIn data, share of members who are AI engineering talent, 2016-2024 https://oecd.ai/en/wonk/ai-workforce-what-linkedin-data-reveals-about-ai-talent-trends-in-oecd-ai-live-data |
| Recent growth in Germany | AI researchers and engineers up 65% in 2025, to over 17,000 | Interface, *Talent in, Talent out*, 29 Apr 2026 https://www.interface-eu.org/publications/talent-in-talent-out |
| Money going into AI | $252.3 billion corporate AI investment in 2024; private investment up 44.5% in one year (global) | Stanford HAI, *AI Index 2025* https://hai.stanford.edu/ai-index/2025-ai-index-report/economy |
| Share facing the bottleneck | 5 in 10 name bureaucracy in getting public compute in time; 5 in 10 prefer managed environments over raw machines; 7 in 10 name compute cost | Interface, Poland AI Factory study, 1 Jul 2026 (10 interviews) https://www.interface-eu.org/publications/public-compute-applied-ai-startups |
| Time lost to setup | 24% of developers spend 11-20 hours a month configuring or setting up ML; 34% spend 0-10 | Civo survey of about 500 developers, late 2023, as reported by TechRadar https://techradar.com/pro/machine-learning-projects-are-too-time-consuming-according-to-developers |

### Our estimates (show the working on the slide or in the speaker notes)

- **People in Europe facing the bottleneck today:** 325,000 × 50% ≈ **162,500 AI professionals.**
- **Hours lost to setup:** 162,500 people × 10-20 hours a month ≈ **1.6-3.3 million hours a month, or about 20-39 million hours a year.** A conservative 5 hours a month still gives about 0.8 million hours a month (about 10 million a year).
- **Growing:** at the ~11% yearly growth of the AI talent pool, Europe reaches about 400,000 AI professionals by 2028 and about 490,000 by 2030, so the people facing the bottleneck grow to about 200,000 (2028) and 250,000 (2030).

### The line

> AI investment grew 44.5% in a single year, and Europe's AI workforce, now about 325,000 people, has been growing about 11% a year. Half of them say the barrier is getting compute in a usable, managed form, and setup eats 10 to 20 hours a month. That's roughly 160,000 people and up to 39 million hours a year spent setting up instead of building. postharmonic gives those hours back.

Caveats to keep in the speaker notes: the 50% comes from 10 interviews in Poland; the growth and investment rates are global or UK, not EU-only; the hours come from a developer survey, not a researcher survey.
