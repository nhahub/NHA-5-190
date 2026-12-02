# Wardrobe Utility Score (WUS)

WUS estimates the utility of adding a wardrobe item:

`WUS = w_n*delta_n + w_c*avg_ocs + w_p*preference + w_se*season - w_r*redundancy`

`delta_n` is the capped normalized count of additional useful outfits. The current proposed configuration uses positive weights 0.30/0.30/0.20/0.20, redundancy penalty 0.25, cap 20 and improvement threshold 0. These are starting values only; they have not been tuned on real wardrobe outcomes or approved as final.

Missing and invalid signals are reported and not imputed as zero. Available positive weights are renormalized. Missing redundancy removes the penalty. With no positive signal the candidate is unscorable. If the number of new outfits is zero, `avg_ocs` is defined as zero.

The integration adapter consumes Omar's actual gap-analysis product records and maps their field names to WUS. Season is populated only from an explicit season-dimension score; an aggregate context score is retained separately and never substituted for season. Preference and season remain null when no validated producer supplies them.

The sample inputs and sensitivity analysis are illustrative. Final weights and thresholds require team approval and evaluation on real, representative wardrobes.
