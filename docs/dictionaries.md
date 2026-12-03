# Pass 1 text retention

## Coding the topicality audit

Use the topic in the sheet filename. Enter `yes` in `topical_yes_no` when the supplied text substantively concerns that conflict, its policies, its developments or their effects. Enter `no` for unrelated senses, incidental mentions and items where the supplied text gives insufficient evidence of topicality. Judge the text as displayed and keep the selection key separate. The audit measures topicality in the sampled English authored-post frame. A `yes` judgment makes no claim about the author's political stance.

The lists in `config/superset_terms.toml` retain candidate text for later dictionary development and recall checks. Hits carry no stance implication. Retention deliberately tolerates false positives, especially for general conflict terms, place names and surnames. It applies to authored text in all languages and dates.

Matching applies Unicode NFKC and case folding, then uses Unicode word boundaries. In phrases, whitespace and ASCII hyphens are accepted between words. Hashtag punctuation is a boundary, so `#ceasefire` matches `ceasefire`. Joined hashtag spellings need their own entries. A row contributes once per matched term and once per topic, with overlap allowed between topics. The stored text is the released text. The publisher's mention replacement can remove keyword evidence or alter text outside mentions. Numeric pseudonyms, including doubled-at-sign forms, carry no topic information. See [the data contract](data_contract.md#clocks-text-and-action-precedence).

## Israel–Palestine

| Terms | Reason for retaining |
| --- | --- |
| `israel`, `israeli`, `israelis` | State name, adjective and plural demonym. |
| `palestine`, `palestinian`, `palestinians` | Territory name, adjective and plural demonym. |
| `gaza`, `gaza strip`, `gazastrip`, `gazans` | Short name, full name, joined tag and residents of the main conflict area. |
| `west bank`, `westbank` | Territory affected by related violence and settlement policy, including the joined tag. |
| `jerusalem`, `rafah`, `khan younis`, `ramallah`, `jenin` | Jerusalem's contested status, Gaza operations and crossing discussions in Rafah and Khan Younis, and West Bank governance or operations in Ramallah and Jenin. |
| `hamas`, `idf`, `netanyahu` | Armed group, Israeli military abbreviation and Israeli prime minister used in discussions of the war. |
| `unrwa`, `hezbollah` | Refugee relief agency and armed group appearing in coverage of aid and regional escalation. |
| `al aqsa`, `alaqsa` | Religious site and wording used in discussion of the 7 October attack, including the joined tag. |
| `ceasefire`, `ceasefires`, `cease fire`, `humanitarian pause`, `truce` | Spelling and number variants of the candidate proposition, plus related terms for temporary cessation. |
| `hostage`, `hostages` | Singular and plural terms for a principal subject of ceasefire negotiations. |
| `october 7`, `october7`, `oct7`, `7 october` | Two date orders and two compact forms used to refer to the attack. |
| `free palestine`, `freepalestine`, `standwithisrael`, `bringthemhomenow` | Solidarity and hostage-release slogans, including common joined tags. |
| `zionism`, `zionist`, `zionists`, `anti zionism`, `antizionism` | Movement name, singular and plural labels, and spaced and closed forms for opposition to it. |
| `apartheid`, `genocide`, `occupation` | Terms for prominent allegations and legal or political disputes around the conflict. |
| `nakba`, `settlers`, `settlements` | Historical displacement, actors in settlement expansion and the settlements themselves. |

## Russia–Ukraine

| Terms | Reason for retaining |
| --- | --- |
| `ukraine`, `ukrainian`, `ukrainians`, `russia`, `russian`, `russians` | Both state names, their adjectives and plural demonyms. |
| `kyiv`, `kiev`, `kharkiv`, `kherson`, `odesa`, `odessa`, `mariupol` | Capital spelling variants and cities associated with attacks, occupation or counteroffensives. Both Odesa spellings capture separate usages. |
| `donbas`, `donbass`, `donetsk`, `luhansk`, `bakhmut`, `avdiivka` | Eastern region spelling variants, two regions at the centre of the war, and two focal battles. |
| `crimea`, `zaporizhzhia`, `bucha` | Annexed peninsula, the occupied region and nuclear plant, and the site of widely discussed killings. |
| `kremlin`, `moscow`, `putin` | Government metonym, capital used as a metonym and Russian president. |
| `zelensky`, `zelenskyy`, `zelenskiy` | Transliteration variants of the Ukrainian president's name. |
| `wagner`, `prigozhin` | Mercenary group and its leader, both used in discussion of the war and the 2023 mutiny. |
| `nato`, `himars`, `atacms`, `f16`, `leopard 2`, `storm shadow` | Military alliance and specific systems discussed in international military assistance. The `f16` entry covers the compact aircraft spelling. |
| `military aid`, `ukraine aid`, `ukraineaid`, `aid to ukraine` | General assistance phrase and explicit country-specific wording, including the joined tag. |
| `slava ukraini`, `slavaukraini`, `standwithukraine`, `supportukraine` | Solidarity slogans in transliteration or English, including joined tags. |
| `russiaukrainewar`, `ukrainewar`, `ukrainerussiawar`, `russian invasion` | Joined tags that name the war and a common phrase naming the invasion. |
| `ceasefire`, `cease fire`, `truce`, `sanctions`, `occupation` | Common terms in debate over a cessation, economic pressure and territorial control. |
| `україна`, `украина`, `росія`, `россия`, `київ`, `киев` | Ukrainian and Russian spellings of Ukraine, Russia and Kyiv. |

# Pass 2 study dictionaries v0

The v0 draft uses the English-authored, in-window population from the 2,000-member prefix. The strict v0 dictionary freezes with the analysis plan on **Monday 7 December 2026**. Nicola completes the full-data topicality audit by **Saturday 12 December**. The audit describes dictionary performance and leaves the frozen strict v0 dictionary fixed. See [prefix-only counts](../results/pass2_diagnostics_v0.json). The strict dictionary anchors the Phase A joins and evidence split. Broad includes every strict term plus its additions below. The unchanged Pass 1 superset supplies the near-miss frame and also has its own counts. New compact forms and camel-case parsing can put a study hit outside that original frame.

Match the released text with Unicode NFKC and case folding. Recognize whole words and phrases across whitespace and common hyphens. Search both the intact hashtag and its camel-case or underscore-separated words. Thus `#FreeGaza`, `#IsraelHamasWar`, and `#StandWithUkraine` are recognized. Treat numeric pseudonyms such as `@123` and `@@123` as separators that cannot connect a phrase. The publisher's transformations can also obscure keywords inside or outside mentions, so there can be missed topical posts. The random coding draw covers that part of the frame.

Evaluate the topics independently. Each post contributes once per topic and tier. A post containing only `ceasefire` hits both broad dictionaries and neither strict dictionary. A post containing both core topic names can hit both strict dictionaries and anchor events in both populations. The overlap totals report the number of unique posts hitting both dictionaries at the same tier.

## Israel–Palestine strict

| Terms | Reason |
| --- | --- |
| `gaza`, `gaza strip`, `gazastrip`, `gazans` | Main conflict area, its full and joined names, and its residents. |
| `palestine`, `palestinian`, `palestinians` | Territory and demonyms central to the topic. |
| `hamas` | Named armed group and direct actor in the war. |
| `west bank`, `westbank` | Territory central to related violence and settlement policy, including its joined tag. |
| `rafah`, `khan younis` | Gaza operations, displacement and crossing discussions. |
| `unrwa` | Relief agency central to coverage of aid and refugees. |
| `al aqsa`, `alaqsa` | Religious site and attack-related wording, including the joined form. |
| `nakba` | Historical displacement that recurs in discussion of the conflict. |
| `israel hamas war`, `israelhamaswar` | Explicit conflict name and joined tag. |
| `free gaza`, `freegaza`, `free palestine`, `freepalestine` | Explicit geographic solidarity slogans and joined tags. |
| `stand with israel`, `standwithisrael` | Explicit solidarity slogan and its joined tag. |
| `bring them home now`, `bringthemhomenow` | Hostage-release slogan and joined tag. |

## Israel–Palestine broad additions

| Terms | Reason |
| --- | --- |
| `israel`, `israeli`, `israelis` | State name and demonyms also occur in coverage outside the conflict. |
| `jerusalem`, `ramallah`, `jenin` | Places relevant to governance, contested status or operations, also mentioned in other contexts. |
| `idf`, `netanyahu`, `hezbollah` | Military abbreviation, political leader and armed group that can occur in other contexts or related regional coverage. |
| `ceasefire`, `ceasefires`, `cease fire`, `humanitarian pause`, `truce` | Wording about stopping hostilities that is shared across conflicts. |
| `hostage`, `hostages` | Subject of negotiations with other possible referents. |
| `october 7`, `october7`, `oct7`, `7 october` | Date aliases for the attack that can also identify an unrelated date. |
| `zionism`, `zionist`, `zionists`, `anti zionism`, `antizionism` | Political movement and related terms relevant to the topic that also occur in broader historical and political discussion. |

The superset keeps stand-alone `apartheid`, `genocide`, `occupation`, `settlers`, and `settlements` for near-miss coding. These terms have several other referents and need context when coded.

## Russia–Ukraine strict

| Terms | Reason |
| --- | --- |
| `ukraine`, `ukrainian`, `ukrainians` | Country name and demonyms that directly identify the smaller geographic focus. Code cultural or sports uses for precision. |
| `kharkiv`, `kherson`, `mariupol`, `zaporizhzhia` | Places that recur in coverage of attacks, occupation, or the nuclear plant. |
| `donbas`, `donbass`, `donetsk`, `luhansk` | Two spellings for the eastern region and names of the two regions central to the war. |
| `bakhmut`, `avdiivka`, `bucha` | Focal battles and the site of widely discussed killings. |
| `russian invasion` | Common phrase for the invasion. |
| `russia ukraine war`, `russiaukrainewar`, `ukraine war`, `ukrainewar`, `ukraine russia war`, `ukrainerussiawar` | Explicit conflict names in prose and joined tags. |
| `ukraine aid`, `ukraineaid`, `aid to ukraine` | Explicit assistance wording and a joined tag. |
| `slava ukraini`, `slavaukraini`, `stand with ukraine`, `standwithukraine`, `support ukraine`, `supportukraine` | Transliteration and English solidarity slogans with joined forms. |

## Russia–Ukraine broad additions

| Terms | Reason |
| --- | --- |
| `russia`, `russian`, `russians`, `kremlin`, `moscow`, `putin` | State, demonyms, metonyms and leader that also occur in unrelated coverage. |
| `kyiv`, `kiev`, `odesa`, `odessa`, `crimea` | Geographic referents used in war coverage and other contexts, including spelling variants. |
| `zelensky`, `zelenskyy`, `zelenskiy`, `prigozhin` | Ukrainian president's transliterations and the leader of the Wagner group. Their mentions can require context. |
| `himars`, `atacms`, `f16`, `f 16`, `leopard 2`, `storm shadow` | Weapon systems discussed in military assistance coverage, also discussed in other contexts. |
| `military aid` | Assistance phrase without a country qualifier. |
| `ceasefire`, `ceasefires`, `cease fire`, `truce` | Wording about stopping hostilities that is shared across conflicts. |
| `україна`, `украина`, `росія`, `россия`, `київ`, `киев` | Ukrainian and Russian place-name forms that can appear in otherwise English language-tagged text. |

The superset keeps stand-alone `wagner`, `nato`, `sanctions`, and `occupation` for near-miss coding. Their uses include other people, countries, policy areas and conflicts.
