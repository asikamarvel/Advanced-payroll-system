# Dev-Afrique Payroll

Payroll calculation system with Harvest time tracking integration.

## Setup

```bash
pip install -r requirements.txt
python app.py
```

Open http://localhost:5000

## Usage

1. Export time data from Harvest as Excel pivot table
2. Upload the file in the web interface
3. Review calculated payroll
4. Download Excel report

## Configuration

Edit files in `config/` folder:
- `cadres.yaml` - Rate cards by cadre level
- `staff.yaml` - Staff registry with contract details
- `contracts.yaml` - Contract types and tax rates
- `deductions.yaml` - Tax and deduction settings
- `projects.yaml` - Project billing classification

## Contract Types

- **Fixed Base**: Monthly base + extra pay for billable hours beyond threshold
- **Flexible**: Pay per billable hour only
- **Fixed**: Fixed monthly amount regardless of hours

## Tax Rates

- Local (NGN): 5% WHT
- Regional (USD): 10% WHT

---

*demo by Omaxil technologies*
