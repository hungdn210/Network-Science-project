from zipfile import ZipFile

import pytest

from wtad.s2 import reproduce_pilot


def test_conover_components_and_directed_aggregation(tmp_path):
    retweets = [
        (10, 11, "retweet", 100), (10, 11, "retweet", 1_814_500), (11, 12, "retweet", 1_814_600),
        (10, 12, "retweet", 1_814_700), (10, 10, "retweet", 1_814_800),
    ]
    mentions = [
        (10, 11, "reply", 1_814_501), (10, 11, "reply", 1_814_502), (11, 12, "reply", 1_814_503),
        (12, 10, "reply", 1_814_504), (13, 10, "reply", 1_814_505), (12, 12, "reply", 1_814_506),
    ]
    labels = {10: "left", 11: "right", 12: "left", 13: "-", 40: "right", 41: "left"}
    path = tmp_path / "example.zip"
    with ZipFile(path, "w") as archive:
        for scope, rows, mapped in (
            ("retweet", retweets, {10: 0, 11: 1, 12: 2}),
            ("mention", mentions, {10: 2, 11: 0, 12: 1, 13: 3}),
            ("all", retweets + mentions + [(40, 41, "reply", 1_814_507)], {node: node for node in labels}),
        ):
            archive.writestr(f"{scope}.nodes", "".join(f"{i}\t{labels[node]}\n" for node, i in mapped.items()))
            archive.writestr(f"{scope}.edgelist", "".join(
                f"{mapped[a]}\t{mapped[b]}\t{kind}\t0\t{timestamp}\t#tag\n" for a, b, kind, timestamp in rows
            ))

    result, eligible, shared_labels = reproduce_pilot(path)
    retweet, mention = (result["published_labels"][layer] for layer in ("retweet", "mention"))
    assert (eligible["retweet"][0].actor, eligible["retweet"][0].target) == (11, 10)
    assert shared_labels[11] == "B"
    assert retweet["events"]["counts"] == {"A": {"A": 1, "B": 1}, "B": {"A": 2, "B": 0}}
    assert mention["events"]["counts"] == {"A": {"A": 1, "B": 2}, "B": {"A": 1, "B": 0}}
    assert retweet["pairs"]["cross_share"] == mention["pairs"]["cross_share"] == 2 / 3
    assert mention["events"]["directional_shares"]["AB"]["share_of_sender_side"] == pytest.approx(2 / 3)
    assert mention["events"]["directional_shares"]["BA"]["share_of_all"] == 1 / 4
    assert mention["attrition"]["input_events"] == 6
    assert mention["attrition"]["events_dropped_for_labels"] == 1
    assert mention["attrition"]["labelled_self_events_dropped"] == 1
    assert result["holdout"]["labelled_accounts"] == 2
    assert result["holdout"]["early_retweet_labels"]["retweet"]["events"]["total"] == 1
