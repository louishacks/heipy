# Methods

| Operation | Method | Headline |
|---|---|---|
| `describe` | Mean, median, sample standard deviation (n - 1), quartiles by linear interpolation | `mean` |
| `correlation` | Pearson's r or Spearman's rho, two-sided test of no association (`scipy.stats.pearsonr`, `spearmanr`) | `r` |
| `regression` | Ordinary least squares, two-sided test of slope = 0 (`scipy.stats.linregress`) | `slope` |
| `compare_means` | Welch's two-sample t-test, unequal variances (`scipy.stats.ttest_ind`) | `difference` |

Verification recomputes the headline statistic with plain NumPy formulas (average ranks
for Spearman) and requires agreement within 1e-8 (relative for large values).

Fixed wording rules:

- Strength of |r|: < 0.1 negligible, < 0.3 weak, < 0.5 moderate, < 0.7 strong, otherwise
  very strong. These are conventions, not laws.
- Significance level: 5 %. p-values under 0.0001 are shown as "p < 0.0001".
- Samples under 30 observations carry a small-sample caveat.
- Every correlation and regression carries "Correlation does not imply causation."
