// Two-stage DCF: the same formula as Python's ui/finance.dcf_value.
// The dcf.test.ts test checks the same reference values as tests/test_api_fin.py.

export interface DcfResult {
  enterprise: number;
  equity: number;
  perShare: number;
  terminalShare: number;
}

/** `years` years of growth `growth`, then perpetual growth `terminalGrowth`. */
export function dcfValue(
  fcf: number,
  growth: number,
  years: number,
  terminalGrowth: number,
  discount: number,
  netDebt: number,
  shares: number,
): DcfResult | null {
  if (discount <= terminalGrowth || shares <= 0) return null;
  let pv = 0;
  let flow = fcf;
  for (let year = 1; year <= years; year++) {
    flow *= 1 + growth;
    pv += flow / (1 + discount) ** year;
  }
  const terminal = (flow * (1 + terminalGrowth)) / (discount - terminalGrowth);
  const pvTerminal = terminal / (1 + discount) ** years;
  const enterprise = pv + pvTerminal;
  const equity = enterprise - netDebt;
  return {
    enterprise,
    equity,
    perShare: equity / shares,
    terminalShare: enterprise ? pvTerminal / enterprise : 0,
  };
}

/** Sensitivity table axes as in the old Streamlit view: r +-2 pp, g +-1 pp. */
export const DISCOUNT_STEPS = [-0.02, -0.01, 0, 0.01, 0.02];
export const TERMINAL_STEPS = [-0.01, -0.005, 0, 0.005, 0.01];
