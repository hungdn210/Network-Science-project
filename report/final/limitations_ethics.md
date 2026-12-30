# Limitations

The archive covers Bluesky's first year, which was by invitation only until February 2024. We study English posts on two conflicts and mostly accounts that use all three reactions. Less active people may behave differently: with all accounts, the Israel–Palestine gap between replies and reposts is −0.4{{res:follow_only_israel_palestine.rq1.robustness.all_retained.estimate|1}} instead of −0.8{{res:follow_only_israel_palestine.rq1.primary.estimate|1}} points. We do not see who read a post and stayed silent.

Our dictionaries miss posts that discuss a conflict without using one of the terms. The networks are also smaller than they could be, because 30% of the topical posts were set aside at random for political labels.

The score counts shared follows and says nothing about opinions. Two distant accounts may still agree on the conflict. People who share many follows may react to each other because they are similar, because they influence each other, or because they see the same content. Our data cannot separate these explanations [@shalizi2011].

The archive has one undated follow snapshot. Some follows may have come after a reaction, or because of it. On posts from the last 61 days, closest to the snapshot, the Israel–Palestine gap is −1.7{{res:follow_only_israel_palestine.rq1.robustness.snapshot_window.estimate|1}} points. The December follow lists are closer in time, but also later than the posts.

The December sample covers one week, 48 hours of reactions per post and at most ten reactors per post and type. Single archive weeks vary so much that one week cannot settle a gap as small as the one for quotes. Accounts and events also differ, so we cannot say why a result changed.

The archive comparison of replies and reposts and the reading of the December quote test were fixed in advance. The archive tests of quotes against random networks, plain overlap and the weekly ranges came after the first results and are exploratory.

The Israel–Palestine communities change between runs of the algorithm (mean adjusted Rand index 0.57{{res:follow_communities_israel_palestine.partition.adjusted_rand_index.mean|2}}), so we do not interpret single accounts. The bridging test splits the links into two halves. An active account has many links in both, so part of its stable role may only reflect activity.

# Ethics and data availability

People did not write these public posts for research, and political views are sensitive. We publish totals only and infer no political position in our results. The repository contains no post texts, account identifiers or labels. For December we checked post texts in memory without storing them. The account identifiers and follow lists stay private and will be deleted after grading.

The archive is on Zenodo [@faillaArchive]. Our code, settings and aggregate results are on GitHub (https://github.com/hungdn210/Network-Science-project), with a guide to rebuild them. The community results and the December results also need private files. Graders can ask us for access to them.

<!-- TO CONFIRM with Phi Hung Nguyen before submission: how graders get access (docs/REBUILD.md, section 5). -->
