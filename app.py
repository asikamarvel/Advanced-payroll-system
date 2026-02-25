"""Dev-Afrique Payroll System."""

import os
from pathlib import Path
from datetime import datetime
from decimal import Decimal
from typing import Dict
from flask import Flask, render_template, request, jsonify, send_file, session
import pandas as pd
import yaml

import sys
sys.path.insert(0, str(Path(__file__).parent))

from src.calculator_v2 import PayrollCalculator, StaffMember, PayrollBreakdown
from src.currency import get_currency_converter
from src.report import PayrollReport

app = Flask(__name__, template_folder='templates', static_folder='static')
app.secret_key = os.urandom(24)

UPLOAD_FOLDER = Path(__file__).parent / 'uploads'
OUTPUT_FOLDER = Path(__file__).parent / 'output'
CONFIG_DIR = Path(__file__).parent / 'config'

UPLOAD_FOLDER.mkdir(exist_ok=True)
OUTPUT_FOLDER.mkdir(exist_ok=True)

app.config['UPLOAD_FOLDER'] = str(UPLOAD_FOLDER)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

calculator = PayrollCalculator(config_dir=str(CONFIG_DIR))
currency_converter = get_currency_converter(use_mock=True, config_dir=str(CONFIG_DIR))


def load_staff_registry() -> Dict[str, StaffMember]:
    staff_file = CONFIG_DIR / 'staff.yaml'
    staff_dict = {}
    
    if staff_file.exists():
        with open(staff_file, 'r') as f:
            staff_data = yaml.safe_load(f)
        
        for entry in staff_data.get('staff', []):
            name = entry.get('name', '')
            normalized_name = ' '.join(name.lower().split())
            staff_dict[normalized_name] = StaffMember(
                name=name,
                cadre=entry.get('cadre', 'analyst'),
                contractor_type=entry.get('contractor_type', 'local'),
                contract_structure=entry.get('contract_structure', 'fixed_base'),
                hmo_deduction=entry.get('hmo_deduction', 0.0),
                fixed_amount=entry.get('fixed_amount', 0.0)
            )
    
    return staff_dict


def lookup_staff(staff_registry: Dict[str, StaffMember], name: str) -> StaffMember:
    normalized_name = ' '.join(name.lower().split())
    return staff_registry.get(normalized_name)


def parse_harvest_excel(filepath: str) -> dict:
    try:
        df = pd.read_excel(filepath, header=1)
        first_col = str(df.columns[0]).strip().lower()
        if first_col not in ['names', 'name', 'row labels', 'staff']:
            df = pd.read_excel(filepath)
    except:
        df = pd.read_excel(filepath)
    
    name_col = df.columns[0]
    
    project_cols = []
    for col in df.columns[1:]:
        col_str = str(col).strip().lower()
        if col_str not in ['grand total', 'total', 'unnamed']:
            project_cols.append(col)
    
    users_data = {}
    
    for idx, row in df.iterrows():
        staff_name = str(row[name_col]).strip()
        
        if not staff_name or staff_name.lower() in ['grand total', 'total', '', 'nan', 'names', 'name']:
            continue
        
        hours_by_project = {}
        for project in project_cols:
            hours = row.get(project, 0)
            if pd.notna(hours) and hours != '' and hours != 0:
                try:
                    hours_val = float(hours)
                    if hours_val > 0:
                        project_name = str(project).strip()
                        hours_by_project[project_name] = hours_val
                except (ValueError, TypeError):
                    pass
        
        if hours_by_project:
            users_data[staff_name] = hours_by_project
    
    return users_data


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400
    
    file = request.files['file']
    
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
    
    if not file.filename.endswith(('.xlsx', '.xls', '.csv')):
        return jsonify({'error': 'Please upload an Excel or CSV file'}), 400
    
    try:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"harvest_upload_{timestamp}.xlsx"
        filepath = UPLOAD_FOLDER / filename
        file.save(str(filepath))
        
        users_hours = parse_harvest_excel(str(filepath))
        staff_registry = load_staff_registry()
        usd_rate = currency_converter.get_exchange_rate("NGN", "USD")
        
        results = []
        period = datetime.now().strftime('%B %Y')
        
        for name, hours_by_project in users_hours.items():
            staff = lookup_staff(staff_registry, name)
            
            if staff is None:
                staff = StaffMember(name=name, cadre="analyst", contractor_type="local")
            
            payroll = calculator.calculate_payroll(staff=staff, hours_by_project=hours_by_project, period=period)
            
            total_hours = payroll.hours.total_hours
            total_billable = payroll.hours.local_billable_hours + payroll.hours.regional_billable_hours
            
            results.append({
                'name': staff.name,
                'cadre': staff.cadre.replace('_', ' ').title(),
                'contractor_type': staff.contractor_type.title(),
                'total_hours': float(total_hours),
                'billable_hours': float(total_billable),
                'non_billable_hours': float(payroll.hours.non_billable_hours),
                'local_billable_hours': float(payroll.hours.local_billable_hours),
                'regional_billable_hours': float(payroll.hours.regional_billable_hours),
                'extra_local_billable': float(payroll.hours.extra_local_billable_hours),
                'extra_regional_billable': float(payroll.hours.extra_regional_billable_hours),
                'base_payment': float(payroll.base_payment),
                'local_billable_fees': float(payroll.local_billable_fees),
                'regional_billable_fees': float(payroll.regional_billable_fees),
                'gross_pay': float(payroll.gross_compensation),
                'withholding_tax': float(payroll.withholding_tax),
                'hmo_deduction': float(payroll.hmo_deduction),
                'total_deductions': float(payroll.total_deductions),
                'net_pay': float(payroll.net_compensation),
                'currency': payroll.currency,
                'notes': payroll.calculation_notes
            })
        
        session['last_results'] = results
        session['last_period'] = period
        
        totals = {
            'total_hours': sum(r['total_hours'] for r in results),
            'billable_hours': sum(r['billable_hours'] for r in results),
            'gross_pay': sum(r['gross_pay'] for r in results),
            'total_deductions': sum(r['total_deductions'] for r in results),
            'net_pay': sum(r['net_pay'] for r in results)
        }
        
        return jsonify({
            'success': True,
            'period': period,
            'exchange_rate': usd_rate,
            'staff_count': len(results),
            'results': results,
            'totals': totals
        })
        
    except Exception as e:
        import traceback
        return jsonify({'error': str(e), 'trace': traceback.format_exc()}), 500


@app.route('/staff')
def staff_management():
    staff_registry = load_staff_registry()
    staff_list = [
        {
            'id': idx,
            'name': s.name,
            'cadre': s.cadre,
            'contractor_type': s.contractor_type,
            'contract_structure': s.contract_structure,
            'hmo_deduction': s.hmo_deduction
        }
        for idx, (name, s) in enumerate(staff_registry.items())
    ]
    
    cadres = calculator.get_all_cadres()
    return render_template('staff.html', staff=staff_list, cadres=cadres)


@app.route('/staff/update', methods=['POST'])
def update_staff():
    data = request.json
    
    try:
        staff_file = CONFIG_DIR / 'staff.yaml'
        with open(staff_file, 'r') as f:
            staff_data = yaml.safe_load(f)
        
        staff_name = data.get('name')
        for entry in staff_data.get('staff', []):
            if entry.get('name', '').lower() == staff_name.lower():
                entry['cadre'] = data.get('cadre', entry.get('cadre'))
                entry['contractor_type'] = data.get('contractor_type', entry.get('contractor_type'))
                break
        
        with open(staff_file, 'w') as f:
            yaml.dump(staff_data, f, default_flow_style=False)
        
        return jsonify({'success': True})
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/download')
def download_report():
    results = session.get('last_results')
    period = session.get('last_period', 'Payroll')
    
    if not results:
        return "No payroll data. Upload a file first.", 400
    
    try:
        from src.calculator_v2 import PayrollBreakdown, HoursBreakdown
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"payroll_{period.replace(' ', '_')}_{timestamp}.xlsx"
        filepath = OUTPUT_FOLDER / filename
        
        export_data = []
        for r in results:
            export_data.append({
                'Staff Name': r['name'],
                'Cadre': r['cadre'],
                'Contractor Type': r['contractor_type'],
                'Total Hours': r['total_hours'],
                'Billable Hours': r['billable_hours'],
                'Non-Billable Hours': r['non_billable_hours'],
                'Base Payment': r.get('base_payment', 0),
                'Local Billable Fees': r.get('local_billable_fees', 0),
                'Regional Billable Fees': r.get('regional_billable_fees', 0),
                'Gross Pay': r['gross_pay'],
                'WHT': r['withholding_tax'],
                'HMO': r.get('hmo_deduction', 0),
                'Total Deductions': r['total_deductions'],
                'Net Pay': r['net_pay'],
                'Currency': r['currency']
            })
        
        df = pd.DataFrame(export_data)
        df.to_excel(str(filepath), index=False)
        
        return send_file(str(filepath), as_attachment=True, download_name=filename)
        
    except Exception as e:
        import traceback
        return f"Error: {str(e)}\n{traceback.format_exc()}", 500


@app.route('/config')
def view_config():
    cadres = calculator.cadres_config.get('cadres', {})
    contracts = calculator.contracts_config
    deductions = calculator.deductions_config
    
    return render_template('config.html', cadres=cadres, contracts=contracts, deductions=deductions)


if __name__ == '__main__':
    print("\n" + "="*50)
    print("DEV-AFRIQUE PAYROLL")
    print("="*50)
    print("\nServer: http://localhost:5000")
    print("Press Ctrl+C to stop")
    print("="*50 + "\n")
    
    app.run(debug=True, host='0.0.0.0', port=5000)
