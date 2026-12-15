# 11. The overnight gamma scalper (1DTE)

*Source: as 9.*

- **Rule as stated:** at 13:30 ET, a 1DTE SPX iron fly with its shorts at the next day's
  highest-gamma strike and 30-wide wings. Take profit at 15% of credit or $300; otherwise hold to the
  next day's settlement.
- **Where the edge would live:** **dealer pinning** carried overnight, a structural effect. It is one
  case of 12, held overnight.
- **His live figures:** 53% wins, average win larger than average loss; no amounts given.
- **What would falsify it:** the next day's close lands no nearer the highest-gamma strike than the
  13:30 spot predicts.
- **Data gap:** the store fetches the 0DTE expiry only (`fetch.py` refuses anything else). This needs
  the next day's expiry from 13:30, with its quotes overnight and through the next session. That is a
  fetch extension (a second expiry on each session), and the signal test needs it too, because the
  highest-gamma strike is read from that expiry's own profile.
- **Smallest test:** the signal first. Measure the distance from the next close to the highest-gamma
  strike, against its distance from the 13:30 spot, as in 12(a). Price the fly only if the signal
  exists.
- **Build only if:** as 12, then positive after costs with his take-profit.
- **Retired, not run (2026-10-30, the user's call).** Despite its name it is no gamma scalp: nothing
  is long gamma and nothing is hedged. It is a short 1DTE iron fly, so its only possible edge is
  pinning carried overnight, which is 12(a) held for a night. That read was invalidated rather than
  answered, and no corrected pin test has been declared. The nearest evidence that exists is against
  it: the prior-close pin fly (10) failed, and the overnight 1DTE SPX premium is about fair at mid,
  with the spread and fees taking the rest (19 and 22, design and holdout). Running it would need
  tomorrow's expiry and its open interest from 13:30, which no store holds, and a full pass rule,
  to test a mechanism with no new reason to expect an edge. Reopen only with a new mechanism and a
  newly declared test, as 12 says.
