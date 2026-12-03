"""Check the proposed Poisson standardisation under bipartite stub matching."""

import numpy as np

SEED = 20261203
DRAWS = 40_000
RELATIVE_TOLERANCE = .10


def run():
    rng = np.random.default_rng(SEED)
    for name, degrees, first, second in (
        ("no hub, short lists", [2] * 500, 8, 10),
        ("hub, short lists", [2] * 410 + [180], 8, 10),
        ("hub, long lists", [2] * 410 + [180], 35, 55),
    ):
        # A uniform ordered draw of the focal users' stubs is the marginal of a
        # uniform perfect matching. Count each shared followee once.
        d = np.array(degrees)
        stubs = np.repeat(np.arange(len(d)), d)
        mean = first * second * (d @ (d - 1)) / len(stubs)**2
        common = np.empty(DRAWS)
        hub_shared = 0
        for i in range(DRAWS):
            drawn = rng.choice(stubs, size=first + second, replace=False)
            shared = np.intersect1d(drawn[:first], drawn[first:])
            common[i] = len(shared)
            hub_shared += int(d.max() > 2 and (len(d) - 1) in shared)
        observed_mean = common.mean()
        observed_var = common.var(ddof=1)
        passes = all(abs(actual / mean - 1) <= RELATIVE_TOLERANCE for actual in (observed_mean, observed_var))
        print(f"{name}: null mean=variance={mean:.4f}; simulated mean={observed_mean:.4f}, "
              f"variance={observed_var:.4f}; hub shared={hub_shared / DRAWS:.1%}; both within 10%={passes}")


if __name__ == "__main__":
    run()
