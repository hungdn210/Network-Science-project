# Team guide for Nicola and Claudio

*Who Talks Across the Divide?* · Network Science HS26 · version of 3 December 2026

This guide explains what you need to do for the project, when each task is due, and how to do it. Read it once before you start. It takes about 10 minutes.

---

## 1. The project in one minute

We study whether people on **Bluesky** interact with people who hold the opposite political view. There are three ways to interact with a post:

- **repost**: share it unchanged;
- **reply**: answer it;
- **quote**: share it with your own comment.

We look at two debates, each stated as one clear proposition:

| Topic | Proposition | Side **A** | Side **B** |
|---|---|---|---|
| Israel–Palestine | There should be an immediate ceasefire in Gaza. | supports it | opposes it |
| Russia–Ukraine | International military assistance to Ukraine should continue. | supports it | opposes it |

Our three research questions are:

1. **RQ1.** On the same post, do **replies** connect people on opposite sides more often than **reposts** do?
2. **RQ2.** How much of that difference is explained by replies reaching people whose follow networks overlap less?
3. **RQ3.** Do the remaining cross-side links between people with little follow overlap concentrate on a few "bridge" accounts?

**Why we need you.** To answer these questions we must know which side each user is on. A computer classifier assigns the sides, but it can only learn from **human labels**, and that is your job.

**Why there are two of you.** Two people label the same rows without talking to each other. Their agreement (Cohen's kappa) shows whether the labels can be trusted. On **Tuesday 8 December**, a topic is used only if the agreement is at least **0.60**. A careful, independent reading of the codebook decides whether the project works.

---

## 2. Your tasks, deadlines and hours

### Nicola: main coder (about 24 hours in total)

| # | Task | Size | Time | Due |
|---|---|---|---|---|
| 1 | Read this guide and `codebook_v0.md` | | 0.5 h | before task 2 |
| 2 | **Pilot** stance labels | 40 short posts (20 per topic) | 0.5 h | **Fri 4 Dec, 20:00** |
| 3 | **Development reliability** stance labels | 120 users (60 per topic) | 3 h | **Sun 6 Dec, 22:00** |
| 4 | **Development training** stance labels | 80 users (40 per topic) | 2 h | **Sun 6 Dec, 22:00** |
| 5 | Check-in meeting (each of us presents one part) | | 1 h | Mon 7 Dec |
| 6 | **Topicality** check: is this post about the topic? yes/no | 800 short posts | 3 h | Sat 12 Dec |
| 7 | **Held-out** stance labels: all rows | 200 users per topic that passes on 8 Dec | 5 h | Wed 16 Dec |
| 8 | **RQ2 conversation** coding: all rows | 160 replies and quotes | 3 h | Fri 18 Dec |
| 9 | **Clean-machine rebuild**: rerun the code on your laptop by following `docs/REBUILD.md` and note every difference | | 3 h | Sun 3 Jan |
| 10 | Video: two rehearsals (Tue 5 and Thu 7 Jan) and the recording (Fri 8 Jan) | | 3 h | Fri 8 Jan |

### Claudio: second coder (about 12 hours in total)

| # | Task | Size | Time | Due |
|---|---|---|---|---|
| 1 | Read this guide and `codebook_v0.md` | | 0.5 h | before task 2 |
| 2 | **Pilot** stance labels | 40 short posts (20 per topic) | 0.5 h | **Fri 4 Dec, 20:00** |
| 3 | **Development reliability** stance labels | 120 users (60 per topic) | 3 h | **Sun 6 Dec, 22:00** |
| 4 | Check-in meeting (each of us presents one part) | | 1 h | Mon 7 Dec |
| 5 | **Held-out** stance labels: second coding of half (selected by a seeded rule) | 100 users per topic that passes on 8 Dec | 2.5 h | Wed 16 Dec |
| 6 | **RQ2 conversation** coding: second coding of a random half | 80 replies and quotes | 1.5 h | Fri 18 Dec |
| 7 | Video: two rehearsals (Tue 5 and Thu 7 Jan) and the recording (Fri 8 Jan) | | 3 h | Fri 8 Jan |

**Notes on the schedule**

- **This week only tasks 2–4 (Nicola) and 2–3 (Claudio) are due.** Their files are in your folder now. Phi Hung Nguyen sends the files for later tasks when they are ready.
- If both topics pass on 8 December, the held-out task covers both topics. Nicola's task 7 then becomes about 10 h and Claudio's task 5 about 5 h.
- **Pilot and development rows overlap on purpose.** Nicola and Claudio receive the same texts in a different order and with different IDs. This is how agreement is measured. Do not compare files with each other.
- **The held-out and RQ2 overlap is hidden.** In each stage, a seeded rule selects Claudio's half from Nicola's rows. The sheets use different IDs and row orders and have no overlap markers.
- **If you might miss a deadline, tell Phi Hung Nguyen as early as possible.** The Sunday 6 December deadline matters most, because Tuesday's check depends on it.

---

## 3. How to label stance: the short version

`codebook_v0.md` is the official rulebook; this section only summarises it. When the two disagree, follow the codebook.

### What a row looks like

Each file has three columns: `display_id`, `text` and `label`. You fill in **only** `label`.

- **Pilot rows** contain **one post**.
- **Development and held-out rows** contain **one user**: several posts by the same person, separated by a line with `---`. Give **one label for the user's overall position**.

### The five labels

Type them exactly like this:

| Label | Use it when the user's own words… |
|---|---|
| `A` | clearly **support** the proposition. Gaza: wants an immediate ceasefire. Ukraine: wants military aid to Ukraine to continue, even if smaller. |
| `B` | clearly **oppose** it. Gaza: against an immediate ceasefire, or wants it only later ("not until…" counts as B). Ukraine: wants military aid to end or pause now. |
| `mixed` | clearly take **both sides**, or say they cannot decide between them. In a user row this includes one post saying A and another saying B, with no retraction. |
| `neutral` | discuss the proposition seriously **without taking a side**: reporting, explaining, a genuine question, or explicitly withholding judgment. |
| `insufficient` | are off-topic, mention the topic only in passing, are unclear sarcasm, are a pasted headline with no comment, or are otherwise too unclear to judge. |

### Seven rules that catch most mistakes

1. **Use only the user's own words.** Ignore the opinion of someone they quote or repost, unless the user clearly agrees or disagrees with it.
2. **Do not look anything up**: not the account, not links, not other posts, not the thread.
3. **Humanitarian aid, negotiations and general sympathy are not a position.** "Thoughts with everyone in Gaza" is not `A`. "Send medical supplies to Ukraine" is not `A`.
4. **A user row is judged as a whole.** One clear pole plus neutral or unclear posts gives that pole. A clear A post and a clear B post give `mixed`. Never break a tie by counting posts or guessing which post is newer.
5. **If the user retracts one view and states a new one, use the new one.**
6. **Sarcasm and rhetorical questions** count only when their meaning is clear from the wording. Otherwise use `insufficient`.
7. **Every row needs exactly one label.** If you are unsure, reread the rules and choose the label they point to. Do not leave a row empty.

---

## 4. The topicality check (Nicola, task 6)

The file has the columns `display_id`, `text` and `topical_yes_no`. The topic is in the file name. Type:

- `yes` if the post is really about that conflict, its policies, its events or their effects;
- `no` for unrelated meanings (for example a place name used in another context), passing mentions, or text too short to tell.

`yes` says nothing about which side the author is on. The detailed rule is in `dictionaries.md`, section "Coding the topicality audit".

---

## 5. How to open, fill and return a file

1. **Open** the CSV in **LibreOffice Calc** (free; choose *UTF-8* and *comma* when asked) or in **Excel**. Long texts can span several lines inside one cell; that is fine.
2. **Type labels only in the last column.**
   - Do not edit, sort, add or delete any other cell, row or column.
   - Do not rename the file.
3. **Save as CSV:**
   - in Excel: *File → Save As → "CSV UTF-8 (Comma delimited)"*;
   - in LibreOffice: *Keep current format*, character set *UTF-8*.
4. **Send the completed files to Phi Hung Nguyen** through the same private channel Phi Hung Nguyen used to send them.
   - The `README` in your folder mentions `derived/inbox/...`. That is Phi Hung Nguyen's folder; you just send the files to Phi Hung Nguyen.
5. **Do not change a label after you have sent it.**
   - If you notice a mistake later, tell Phi Hung Nguyen; do not resend a corrected file.
   - Disagreements are discussed only after Phi Hung Nguyen has archived both original files.

---

## 6. Rules: independence and privacy

These texts are real posts by real people about sensitive political topics. Our ethics plan depends on these rules.

- **Work alone.** Do not discuss rows or labels with each other or anyone else until Phi Hung Nguyen says both returns are archived.
- **Keep the files private.**
  - Store them only on your own laptop or in your UZH OneDrive.
  - Do not use Google Drive, Dropbox or other personal cloud storage.
  - Do not take screenshots.
  - Do not forward the files to anyone.
- **Do not paste any text into ChatGPT, DeepL, Google Translate or any other online tool.** Doing so breaks both privacy and independence.
- **Do not search for the users or their posts.**
- **Delete your local copies** once Phi Hung Nguyen confirms that your files arrived and are complete.

---

## 7. Practical tips

- **Pace yourself.** Development rows are about 160 words each, so expect about 1.5 minutes per row. Split the work into two or three sittings and take breaks; tired coders agree less.
- **Start the pilot early.** It is short, and Phi Hung Nguyen checks it on Friday evening. If the pilot shows a misunderstanding, the codebook is clarified for everyone before the development rows count.
- **Message Phi Hung Nguyen for technical problems** (a file will not open, the encoding looks wrong, a row seems broken). Do not ask anyone how to label a specific row.

Thank you. This labelling is the foundation of the whole project.
