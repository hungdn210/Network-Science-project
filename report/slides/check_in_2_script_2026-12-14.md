# Who Talks Across the Divide? Check-in 2 script

Monday 14 December 2026 · Main talk 8:24 · Backups only if asked

## Main talk

### Slide 1 · Who Talks Across the Divide? · 0:15

> Hi, I'm Phi Hung Nguyen. I worked with Nicola and Claudio. We study who talks to whom on Bluesky around two wars. Our main case is Israel and Palestine. We repeat the same study for Russia and Ukraine.

### Slide 2 · One post, three ways to react · 0:20

> During a war, people argue online. A repost spreads a post. A reply talks back under it, and a quote shares it with a comment. We ask where the people who talk back sit in the author's follow network.

### Slide 3 · Who is close? Who connects? · 0:18

> For question one, we compare people reacting to the same post. Are repliers and quoters closer to the author than reposters in the follow network? For question two, do a few accounts carry most of the contact between people who are far apart?

### Slide 4 · The public Bluesky archive · 0:24

> We use the public archive by Failla and Rossetti on Zenodo. It covers February 2023 to March 2024. The timelines tell us what people wrote and what they reacted to. We check those reactions against the interaction file. We also have one snapshot of who follows whom.

### Slide 5 · Start with candidate reactions · 0:09

> We start with about 152 million reactions. These are replies, reposts and quotes.

### Slide 6 · Find the original post · 0:08

> We keep reactions whose original post is in the archive.

### Slide 7 · Drop self-reactions · 0:06

> We drop a reaction when someone reacts to their own post.

### Slide 8 · Keep one copy of each row · 0:06

> We drop repeated rows.

### Slide 9 · Check dates and English · 0:07

> We keep English posts with a usable date.

### Slide 10 · Keep posts with topic keywords · 0:07

> We keep posts with our topic keywords.

### Slide 11 · Leave out a set-aside sample · 0:09

> We also set aside a random 30 percent of topic posts. We leave them out of this analysis.

### Slide 12 · Keep accounts in all three layers · 0:13

> We keep accounts that send or receive reactions in all three networks. That leaves 7,222 accounts.

### Slide 13 · Match scored reactions on each post · 0:14

> For question one, each post needs at least one reply and one repost from these accounts. That leaves 11,984 posts by 2,519 authors.

### Slide 14 · Clean rows become network links · 0:14

> Each account is a node. We build one network for replies, one for reposts and one for quotes. An arrow runs from the person who reacts to the author. The follow network is separate. We use it to measure closeness.

### Slide 15 · Replies go both ways most often · 0:31

> Nicola compared each reaction network with 20 random networks that keep the same degrees. Lectures one and two give us degrees, reciprocity and clustering. Lecture four gives us the random comparison. A reply link goes both ways 22% of the time. The random mean is 2%. The reaction networks also have more triangles. Lecture six helps us read unequal degrees. Many accounts receive no reactions, and some receive many.

### Slide 16 · Start with Alice’s follows · 0:12

> Alice writes a post. Anna replies and Ben reposts. To measure closeness, start with the list of accounts that Alice follows.

### Slide 17 · Shared follows light up · 0:15

> Now add Anna's and Ben's lists. A lit column means both people follow the same account. Lecture three gives us neighbourhood overlap. Lecture eleven links shared neighbours to tie strength.

### Slide 18 · Rank against similar list sizes · 0:19

> Long lists share more follows by chance. For each pair we compare the shared count with pairs whose two lists are similar in size. The score runs from zero to one hundred. Higher means more shared follows for those sizes.

### Slide 19 · Mix the posts and replies look closer · 0:14

> First, we mix reactions across all posts. Repliers look closer to the author by 4.5 points. In this view, some posts can contribute many more reactions than others.

### Slide 20 · The same-post gap is small · 0:23

> Now take the mean score for each reaction type on each post. Give every matched post the same weight. The gap shrinks to −0.8 points. The bar moves to the other side of zero. The mix of posts matters for what we see.

### Slide 21 · Swap follows and keep degrees · 0:26

> Lecture two gives us in-degree and out-degree. Lecture four uses random graphs as a baseline. We swap follows while each account keeps its number of follows and its number of followers in our sample. The reactions stay fixed. Curveball swaps several follows at once. We use 1,000 random networks for each topic.

### Slide 22 · Quotes sit outside the random range · 0:34

> The grey bands show the middle range from the random networks. Each dot is our real value, compared with reposts. The reply dot is inside for Israel and Palestine. It is outside for Russia and Ukraine, where one very active author changes the estimate a lot. With the full reference, the gap is −1.9. Quotes are outside in both topics for the common cohort. We added the quote test later.

### Slide 23 · Start with one reaction network · 0:08

> Question two uses one reaction network. We merge replies, reposts and quotes. A link means that one account reacted to another.

### Slide 24 · Keep only the distant links · 0:09

> We keep only the distant links. These are pairs that share few follows for the size of their follow lists.

### Slide 25 · Split the links into two halves · 0:09

> We put each distant link into one of two halves at random. Half one is for choosing. Half two is for checking.

### Slide 26 · Choose the bridge on half 1 · 0:10

> On half one, we count distant partners. Dina has four, more than anyone else. So Dina is our bridge.

### Slide 27 · Remove Dina from half 2 · 0:14

> Now we remove Dina from half two. Three of five links are gone. If we remove Ben instead, only one is gone. Half two played no part in choosing Dina.

### Slide 28 · Now with the real accounts · 0:14

> The real test works the same way. In Israel and Palestine there are 7,222 accounts. We remove one percent, which is 73 accounts. Half two has 41,454 distant links.

### Slide 29 · Remove three kinds of accounts · 0:08

> We compare three choices: bridges, hubs and random accounts. A hub is chosen by all its links, near or distant.

### Slide 30 · Bridges and hubs both matter · 0:24

> Removing the top bridges loses 41% of distant links. Removing the most connected accounts loses 38%. Random removal loses 2%. The random group here is a broad baseline. We could not find equally active accounts for the degree-matched check.

### Slide 31 · The course methods in our study · 0:24

> Lectures three and eleven give us overlap. Two and four give us the random baseline. Seven gives us the removal test. Nicola uses one, two and six for network description. Claudio uses five and eleven to study communities. For centralities, he uses degree, betweenness and PageRank from lecture three.

### Slide 32 · Communities are done · 0:25

> Claudio ran Louvain on the undirected follow network from the cohort. That's lectures five and eleven. He kept the best of 10 runs. The observed modularity is higher than in the random networks. He'll finish bridging and centralities. Nicola will finish the Russia–Ukraine comparison. We will collect a new December sample. We freeze analysis on 20 December. The report is due 10 January.

### Slide 33 · Questions for you · 0:15

> Is our null the right one: keep the number of follows and followers, shuffle the rest? Our main test is inside the random range, quotes are outside. How much can we build on quotes? Does today count as our second checkpoint?

## Backups

### B1 · RQ1 in both topics · As needed

> The main checks are in the first row. Grey text shows the random ranges. Quote minus repost is outside the random range in both topics. For Russia and Ukraine, the intervals are wide and one very active author changes the main gap a lot.

### B2 · RQ2 in both topics · As needed

> Bridging accounts hit distant links more than close links: 41% against 29%. Hubs hit both at about the same rate: 38% against 37%. The planned equal-degree random comparison failed because other accounts were less active.

## Questions the TA may ask

Answer in one or two sentences first. Give the details only if they ask.

### About RQ1

**1. Why do you use shared follows?**
Two people who follow the same accounts live in the same part of the network. It is the neighbourhood overlap from the lecture on weak ties. In matrix form, it is A times A transpose.

**2. Why a score from 0 to 100, and not the raw count?**
Someone who follows 5,000 accounts shares many follows with everybody. So we rank each pair among pairs with lists of similar size. A score of 50 is a normal pair.

**3. Why is the mixed result so different from the same-post result?**
Because of popular posts. A post with many reposts reaches people far from the author. About 6% of the posts hold almost half of all reposts, but only 17% of the replies. So when we mix all posts, reposts look distant. On the same post, this effect is gone.

**4. How does your null model work?**
Take two accounts. They swap some of the follows that they don't share. We do this many times. Every account keeps its number of follows, and every followed account keeps its number of followers in our sample. We made 1,000 random networks like this. The method is called Curveball.

**5. Why not swap two links at a time, as in the lecture?**
It is the same idea and keeps the same degrees. Curveball swaps many links at once, so it is faster. We have about 3.3 million links to shuffle.

**6. How do you know the random networks are random enough?**
We ran four chains and they agree (R-hat is 1.00). Only about 5% of the real links are still there, and the gap is the same at the start and at the end.

**7. Your interval does not include zero, but p is 0.68. Which one is right?**
Both. They ask different questions. The interval says the gap is a bit below zero. The null says a random network with the same degrees is also a bit below zero. So the degrees alone can give a gap like ours.

**8. So you found nothing?**
No, we found two things. First, the simple comparison is misleading. It shows 4.5 points, and the careful one shows almost zero. Second, quotes are different. People who quote a post are about two points further from the author than people who repost it.

**9. How sure are you about quotes?**
Not very sure yet. It holds in both topics, for accounts that use all three reactions. With all accounts, the gap between quotes and reposts is only −0.4, which is inside the random range. The reason is that many reposts come from less active accounts, and these are far from the author too. But quotes also come from further away than replies, by about two points, and that stays with all accounts. We added these tests later, so we call them exploratory. On the 3,973 posts that have all three reactions, the average score is 56 for replies, 56 for reposts and 54 for quotes.

**10. Why would quotes come from further away?**
We don't know. People who quote follow the author a bit less often: 57%, against 60% for people who repost. One idea is that people quote to disagree, or to comment for their own followers. We did not check the text.

**11. Two points out of 100 is small. Does it matter?**
It is small, and we say so. Our main point is the method: compare on the same post, and compare with random networks.

**12. Some checks show a larger gap, like −2.3 for people with no direct follow. Why?**
Those are people who don't follow the author and whom the author doesn't follow. In that group, repliers are further away than reposters, and random networks don't give such a gap. But we see this only for Israel–Palestine, so we are careful.

### About RQ2

**13. What is a distant link?**
A reaction between two people whose overlap is at or below the middle for their list sizes.

**14. Why do you split the data in two?**
If we find the top accounts and test them on the same links, the result is true by construction. So we find them on one half of the pairs and test on the other half. We also swap the halves, and the result is the same.

**15. What did you learn beyond "hubs are important"?**
Bridging accounts hit distant links more than close links: 41% against 29%. Hubs hit both the same: 38% against 37%. So there is something special about bridging accounts, but it is small.

**16. Why don't you compare with random accounts of the same degree?**
We planned that. But the bridging accounts are so active that there are no other accounts like them. So we compare with the most connected accounts instead, and we say that the planned test failed. We also have a first new test, among accounts with the same number of partners. Some have 74% distant partners and some only 28%, and this holds on the other half of the data. But random networks with the same degrees give almost the same difference: 42 points, against 46 in our data. So degrees give most of it.

### About the data and the design

**17. Can you say that replying causes anything?**
No. People choose how to react. We only describe who does what.

**18. When were the follows recorded?**
Around March 2024. Our posts are from the end of June 2023 to March 2024, so some follows are newer than the post. The archive starts in February 2023, but its older posts have no language tag, so we can't tell which ones are English. With only the last 61 days, the gap is −1.7, so it points the same way.

**19. Why only 7,222 accounts?**
We keep accounts that appear in all three networks: replies, reposts and quotes. Then the networks are comparable. With all accounts, the gap between replies and reposts is −0.4 and the interval includes zero.

**20. How do you know the posts are really about the topic?**
We choose posts by keywords. Nicola read 100 of these posts per topic and marked 63 (Israel–Palestine) and 40 (Russia–Ukraine) as on topic. Nicola was strict, and most of those posts had no reactions in our data. So we also checked 100 posts that we really use, with an AI tool: 90 and 80 were on topic. The other posts add noise, but they don't favour replies or reposts, because we compare people on the same post.

**21. Why did you stop labelling political sides?**
Two of us labelled the same 60 accounts in each topic. We agreed on 26 and 33. That is too low. We had a rule for this in advance, so we moved to the follow network.

**22. What is new compared with other Bluesky papers?**
The closest one is Failla and colleagues, 2026. They measure how far reactions reach, but they mix replies, reposts and quotes for that. We compare them on the same post, we use a null model, and we test the bridging accounts on new links.

**23. Is it the same in Russia–Ukraine?**
For RQ2, yes. For quotes, yes. For replies, the gap is −1.9, but the interval is wide and includes zero. It is outside the random range (p = 0.03), but one very active author changes it by almost 2 points. So we don't build on it.

**24. What is still missing?**
Claudio's communities are done. We still need Claudio's bridging and centralities, Nicola's comparison with Russia–Ukraine, a small new sample from Bluesky, and the report. The plan is to finish the analysis on 20 December.

### About the network slide (slide 15)

**25. Replies often go both ways, but RQ1 says replies look like reposts. Is that a contradiction?**
No, we measure two different things. Slide 15 asks if two people react to each other. RQ1 asks if two people follow the same accounts.

**26. How did Nicola make the random networks?**
Take two links, A to B and C to D, and swap them: A to D and C to B. Nicola did ten swaps per link and made 20 networks for each reaction type. Every account keeps its in-degree and out-degree.

**27. Why is assortativity negative?**
People with many links are often linked to people with few links. But the random networks have almost the same value, so the degrees explain most of it.

### About the new sample

**28. Why do you collect new data?**
The quote result came partly from tests that we added later. A new sample is a fair test, because we write down the rules first. The follows are also recorded within days of the posts. In the archive, that gap can be about eight months.

**29. How do you collect it?**
Bluesky has a free public stream of all posts and reposts. We keep seven days of posts about Israel and Palestine, and all reactions in the 48 hours after each post. Then we download the public follow lists.

### About other posts

**30. Is this special to these conflicts?**
We compared with ordinary English posts. There, people who reply are about 2 points closer to the author than people who repost. On posts about the conflicts, this difference is gone. So a conflict post seems to get replies from further away. Random networks with the same degrees do not give that. Quotes come from further away on ordinary posts too. This check is new, so we call it exploratory.

### About the archive and cleaning

**31. Which columns tell you what happened?**
The timeline has `user_id`, `post_id`, `date`, `langs` and `text`. The fields `reply_to`, `repost_from` and `quotes` point to target posts. Their author fields tell us whose post they point to. The follow file gives us `follower` and `followee`.

**32. Why do you need both the timelines and the reaction file?**
The reaction file says who reacted to whom, but not to which post. The timelines say which post. So we build reactions from the timelines and use the reaction file as a check.

**33. What do you drop, and in what order?**
We resolve the target, then remove self-reactions and repeated or conflicting source rows. We check the dates and the target's English tag, then match topic words. We leave out reserved text and exact copies, then form the common cohort. For the main test we keep posts with a scored reply and repost.

**34. Why keep the common cohort?**
It gives all three reaction types the same set of accounts. An account counts in a layer if it sends or receives a reaction. In Israel–Palestine, 7,222 accounts appear in all three. We keep links with both ends in that group and also check results with all retained accounts.

**35. What makes a reaction score possible?**
We need usable follow lists for both the reactor and the post author. With a scored reply and a scored repost on the same post, we have 11,984 posts by 2,519 authors in Israel–Palestine.

**36. What time does a repost carry?**
The archive records the original post's time on the repost row. A reply or quote has the time of the reaction itself.

**37. Why is the Russia–Ukraine reply gap −2.3 on slide 22 but −1.9 in the backup?**
The random networks only shuffle follows inside the cohort. So for that check we rank each pair against cohort pairs only. With that reference the gap is −2.3. With the reference of all retained pairs it is −1.9. For Israel–Palestine both give −0.8.

**38. Why do you set aside 30 percent of topic posts?**
Our first plan needed those posts to label political sides. That plan was dropped, and we kept the same exclusion so the data stayed as fixed in the analysis plan.

### If you don't know

> "That's a good question. I'd like to check it and write to you."
