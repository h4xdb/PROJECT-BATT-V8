from flask import Blueprint, render_template, request, redirect, url_for, flash, make_response, jsonify, send_file
from flask_login import login_required, current_user
from app import db, get_indian_time, format_indian_time
from models import User, Customer, Battery, BatteryStatusHistory, SystemSettings, InventoryItem, StockTransaction, BatteryMaterialUsage, BatteryStaffNote, get_indian_now
from werkzeug.security import generate_password_hash
from datetime import datetime
from sqlalchemy import func
import csv
import io
import json
import tempfile
import os

main_bp = Blueprint('main', __name__)

def create_backup_data():
    """Create backup data structure for the system"""
    backup_data = {
        'timestamp': datetime.now().isoformat(),
        'users': [],
        'customers': [],
        'batteries': [],
        'status_history': [],
        'settings': [],
        'inventory_items': [],
        'stock_transactions': [],
        'material_usage': [],
        'staff_notes': []
    }
    
    # Export users (without passwords for security)
    for user in User.query.all():
        backup_data['users'].append({
            'username': user.username,
            'full_name': user.full_name,
            'role': user.role,
            'created_at': user.created_at.isoformat() if user.created_at else None,
            'active': user.active
        })
    
    # Export customers
    for customer in Customer.query.all():
        backup_data['customers'].append({
            'id': customer.id,
            'name': customer.name,
            'mobile': customer.mobile,
            'created_at': customer.created_at.isoformat() if customer.created_at else None
        })
    
    # Export batteries
    for battery in Battery.query.all():
        backup_data['batteries'].append({
            'id': battery.id,
            'battery_id': battery.battery_id,
            'customer_id': battery.customer_id,
            'battery_type': battery.battery_type,
            'voltage': battery.voltage,
            'capacity': battery.capacity,
            'status': battery.status,
            'inward_date': battery.inward_date.isoformat() if battery.inward_date else None,
            'service_price': battery.service_price,
            'pickup_charge': getattr(battery, 'pickup_charge', 0) or 0,
            # Note: is_warranty_repair removed - using separate warranty system
            'warranty_start_date': battery.warranty_start_date.isoformat() if getattr(battery, 'warranty_start_date', None) else None,
            'warranty_repair_count': getattr(battery, 'warranty_repair_count', 0) or 0,
            'problem_description': getattr(battery, 'problem_description', ''),
            'repair_notes': getattr(battery, 'repair_notes', ''),
            'created_at': battery.created_at.isoformat() if getattr(battery, 'created_at', None) else None,
            'updated_at': battery.updated_at.isoformat() if getattr(battery, 'updated_at', None) else None
        })
    
    # Export status history
    for history in BatteryStatusHistory.query.all():
        backup_data['status_history'].append({
            'id': history.id,
            'battery_id': history.battery_id,
            'status': history.status,
            'comments': history.comments,
            'updated_by': history.updated_by,
            'updated_at': history.updated_at.isoformat() if history.updated_at else None
        })
    
    # Export settings
    for setting in SystemSettings.query.all():
        backup_data['settings'].append({
            'setting_key': setting.setting_key,
            'setting_value': setting.setting_value,
            'updated_at': setting.updated_at.isoformat() if setting.updated_at else None
        })
    
    # Export inventory items if they exist
    try:
        for item in InventoryItem.query.all():
            backup_data['inventory_items'].append({
                'id': item.id,
                'item_name': item.item_name,
                'item_code': item.item_code,
                'category': item.category,
                'unit': item.unit,
                'current_stock': float(item.current_stock),
                'minimum_stock': float(item.minimum_stock),
                'unit_cost': float(item.unit_cost),
                'supplier': item.supplier,
                'active': item.active,
                'created_at': item.created_at.isoformat() if item.created_at else None,
                'last_updated': item.last_updated.isoformat() if item.last_updated else None
            })
    except Exception:
        pass  # Skip if inventory tables don't exist
    
    # Export stock transactions if they exist
    try:
        for transaction in StockTransaction.query.all():
            backup_data['stock_transactions'].append({
                'id': transaction.id,
                'inventory_item_id': transaction.inventory_item_id,
                'transaction_type': transaction.transaction_type,
                'quantity': float(transaction.quantity),
                'unit_cost': float(transaction.unit_cost),
                'total_cost': float(transaction.total_cost),
                'reference_id': transaction.reference_id,
                'notes': transaction.notes,
                'created_by': transaction.created_by,
                'created_at': transaction.created_at.isoformat() if transaction.created_at else None
            })
    except Exception:
        pass  # Skip if transaction tables don't exist
    
    # Export material usage if it exists
    try:
        for usage in BatteryMaterialUsage.query.all():
            backup_data['material_usage'].append({
                'id': usage.id,
                'battery_id': usage.battery_id,
                'inventory_item_id': usage.inventory_item_id,
                'quantity_used': float(usage.quantity_used),
                'unit_cost': float(usage.unit_cost),
                'total_cost': float(usage.total_cost),
                'used_by': usage.used_by,
                'used_at': usage.used_at.isoformat() if usage.used_at else None,
                'notes': usage.notes
            })
    except Exception:
        pass  # Skip if material usage tables don't exist
    
    # Export staff notes if they exist
    try:
        for note in BatteryStaffNote.query.all():
            backup_data['staff_notes'].append({
                'id': note.id,
                'battery_id': note.battery_id,
                'note_type': note.note_type,
                'note_text': note.note_text,
                'created_by': note.created_by,
                'created_at': note.created_at.isoformat() if note.created_at else None
            })
    except Exception:
        pass  # Skip if staff notes table doesn't exist
    
    return json.dumps(backup_data, indent=2)

@main_bp.route('/')
def index():
    return redirect(url_for('main.dashboard'))

@main_bp.route('/dashboard')
@login_required
def dashboard():
    from sqlalchemy import func
    
    # Get statistics for dashboard
    total_batteries = Battery.query.count()
    pending_batteries = Battery.query.filter(Battery.status.in_(['Received', 'Pending'])).count()
    ready_batteries = Battery.query.filter_by(status='Ready').count()
    completed_batteries = Battery.query.filter(Battery.status.in_(['Delivered', 'Returned'])).count()
    not_repairable_batteries = Battery.query.filter_by(status='Not Repairable').count()
    
    # Calculate revenue statistics from delivered batteries (original system only)
    delivered_service_revenue = db.session.query(func.sum(Battery.service_price)).filter(
        Battery.status.in_(['Delivered', 'Returned'])
    ).scalar() or 0
    delivered_pickup_revenue = db.session.query(func.sum(Battery.pickup_charge)).filter(
        Battery.status.in_(['Delivered', 'Returned']), 
        Battery.is_pickup == True
    ).scalar() or 0
    
    # Add warranty repair revenue to main revenue
    from models import WarrantyRepair
    warranty_service_revenue = db.session.query(func.sum(WarrantyRepair.service_price)).filter(
        WarrantyRepair.status == 'Delivered',
        WarrantyRepair.service_price > 0
    ).scalar() or 0
    warranty_pickup_revenue = db.session.query(func.sum(WarrantyRepair.pickup_charge)).filter(
        WarrantyRepair.status == 'Delivered',
        WarrantyRepair.is_pickup == True
    ).scalar() or 0
    
    total_revenue = delivered_service_revenue + delivered_pickup_revenue + warranty_service_revenue + warranty_pickup_revenue
    avg_service_price = db.session.query(func.avg(Battery.service_price + Battery.pickup_charge)).filter(
        Battery.status.in_(['Delivered', 'Returned'])
    ).scalar() or 0
    
    # Recent batteries (only pending and ready - active work)
    recent_batteries = Battery.query.filter(Battery.status.in_(['Pending', 'Ready'])).order_by(Battery.inward_date.desc()).limit(5).all()
    
    return render_template('dashboard.html', 
                         total_batteries=total_batteries,
                         pending_batteries=pending_batteries,
                         ready_batteries=ready_batteries,
                         completed_batteries=completed_batteries,
                         not_repairable_batteries=not_repairable_batteries,
                         recent_batteries=recent_batteries,
                         total_revenue=float(total_revenue),
                         avg_service_price=float(avg_service_price))

@main_bp.route('/battery/entry', methods=['GET', 'POST'])
@login_required
def battery_entry():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. This feature is only available to shop staff and admin.', 'error')
        return redirect(url_for('main.dashboard'))
    
    if request.method == 'POST':
        customer_name = request.form.get('customer_name')
        mobile = request.form.get('mobile')
        mobile_secondary = request.form.get('mobile_secondary')
        battery_type = request.form.get('battery_type')
        voltage = request.form.get('voltage')
        capacity = request.form.get('capacity')
        is_pickup = request.form.get('is_pickup') == '1'
        pickup_charge = float(request.form.get('pickup_charge', 0) or 0)
        
        if not all([customer_name, mobile, battery_type, voltage, capacity]):
            flash('All fields are required.', 'error')
            return render_template('battery_entry.html')
        
        try:
            # Check if customer exists or create new one
            customer = Customer.query.filter_by(mobile=mobile).first()
            if not customer:
                customer = Customer()
                customer.name = customer_name
                customer.mobile = mobile
                customer.mobile_secondary = mobile_secondary
                db.session.add(customer)
                db.session.flush()  # Get customer ID
            
            # Generate battery ID
            battery_id = Battery.generate_next_battery_id()
            
            # Create battery record
            battery = Battery()
            battery.battery_id = battery_id
            battery.customer_id = customer.id
            battery.battery_type = battery_type
            battery.voltage = voltage
            battery.capacity = capacity
            battery.status = 'Received'
            battery.is_pickup = is_pickup
            battery.pickup_charge = pickup_charge
            db.session.add(battery)
            db.session.flush()  # Get battery record ID
            
            # Add initial status history
            status_history = BatteryStatusHistory()
            status_history.battery_id = battery.id
            status_history.status = 'Received'
            status_history.comments = f'Battery received from customer{" - Pickup service" if is_pickup else ""}'
            status_history.updated_by = current_user.id
            db.session.add(status_history)
            
            db.session.commit()
            flash(f'Battery {battery_id} has been successfully registered.', 'success')
            return redirect(url_for('main.receipt', battery_id=battery.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error registering battery: {str(e)}', 'error')
    
    return render_template('battery_entry.html')

@main_bp.route('/technician/panel', methods=['GET', 'POST'])
@login_required
def technician_panel():
    if current_user.role not in ['technician', 'shop_staff', 'admin']:
        flash('Access denied.', 'error')
        return redirect(url_for('main.dashboard'))
    
    batteries = []
    search_query = ''
    
    # Check if there's a search parameter from GET request (e.g., from dashboard links)
    if request.method == 'GET' and request.args.get('search'):
        search_query = request.args.get('search', '').strip()
        if search_query:
            batteries = Battery.query.join(Customer).filter(
                db.and_(
                    Battery.status.in_(['Received', 'Pending']),
                    db.or_(
                        Battery.battery_id.ilike(f'%{search_query}%'),
                        Customer.mobile.ilike(f'%{search_query}%'),
                        Customer.name.ilike(f'%{search_query}%')
                    )
                )
            ).order_by(Battery.inward_date.asc()).all()
            show_full_details = True
        else:
            batteries = Battery.query.filter(
                Battery.status.in_(['Received', 'Pending'])
            ).order_by(Battery.inward_date.asc()).all()
            show_full_details = False
    elif request.method == 'POST':
        search_query = request.form.get('search_query', '').strip()
        
        if search_query:
            # Search by battery ID, customer mobile, or customer name
            batteries = Battery.query.join(Customer).filter(
                db.and_(
                    Battery.status.in_(['Received', 'Pending']),
                    db.or_(
                        Battery.battery_id.ilike(f'%{search_query}%'),
                        Customer.mobile.ilike(f'%{search_query}%'),
                        Customer.name.ilike(f'%{search_query}%')
                    )
                )
            ).order_by(Battery.inward_date.asc()).all()
            show_full_details = True
        else:
            # If no search query, show all pending batteries
            batteries = Battery.query.filter(
                Battery.status.in_(['Received', 'Pending'])
            ).order_by(Battery.inward_date.asc()).all()
            show_full_details = True
    else:
        # GET request - show only battery IDs (minimal view)
        batteries = Battery.query.filter(
            Battery.status.in_(['Received', 'Pending'])
        ).order_by(Battery.inward_date.asc()).all()
        show_full_details = False
    
    # Get inventory items for material usage
    inventory_items = InventoryItem.query.filter_by(active=True).order_by(InventoryItem.item_name).all()
    
    return render_template('technician_panel.html', batteries=batteries, search_query=search_query, show_full_details=show_full_details, inventory_items=inventory_items)

@main_bp.route('/battery/update', methods=['POST'])
@login_required
def update_battery_status():
    if current_user.role not in ['technician', 'shop_staff', 'admin']:
        flash('Access denied.', 'error')
        return redirect(url_for('main.dashboard'))
    
    battery_id = request.form.get('battery_id')
    new_status = request.form.get('status')
    comments = request.form.get('comments', '')
    service_price = request.form.get('service_price', 0)
    warranty_applicable = request.form.get('warranty_applicable')
    
    try:
        battery = Battery.query.get_or_404(battery_id)
        battery.status = new_status
        warranty_decision = ""  # Initialize warranty_decision
        
        # Regular repair - just update price if provided
        if service_price:
            battery.service_price = float(service_price)
        
        # Add status history
        status_history = BatteryStatusHistory()
        status_history.battery_id = battery.id
        status_history.status = new_status
        status_history.comments = comments
        status_history.updated_by = current_user.id
        db.session.add(status_history)
        
        # Note: Warranty repair functionality moved to separate warranty system
        
        db.session.commit()
        
        flash(f'Battery {battery.battery_id} status updated to {new_status}.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error updating battery status: {str(e)}', 'error')
    
    return redirect(url_for('main.technician_panel'))

@main_bp.route('/search', methods=['GET', 'POST'])
@login_required
def search():
    results = []
    search_query = ''
    
    if request.method == 'POST':
        search_query = request.form.get('search_query', '').strip()
        
        if search_query:
            # Search by battery ID or customer mobile
            batteries = Battery.query.join(Customer).filter(
                db.or_(
                    Battery.battery_id.ilike(f'%{search_query}%'),
                    Customer.mobile.ilike(f'%{search_query}%'),
                    Customer.name.ilike(f'%{search_query}%')
                )
            ).all()
            results = batteries
    
    return render_template('search.html', results=results, search_query=search_query)

@main_bp.route('/receipt/<int:battery_id>')
@login_required
def receipt(battery_id):
    battery = Battery.query.get_or_404(battery_id)
    
    def get_shop_name():
        return SystemSettings.get_setting('shop_name', 'Battery Repair Service')
    
    return render_template('receipt.html', battery=battery, get_shop_name=get_shop_name)

@main_bp.route('/bill/<int:battery_id>')
@login_required
def bill(battery_id):
    battery = Battery.query.get_or_404(battery_id)
    # Allow bill generation for completed batteries, including warranty repairs with zero charges
    if battery.status not in ['Ready', 'Delivered', 'Returned']:
        flash('Bill can only be generated for completed repairs.', 'error')
        return redirect(url_for('main.search'))
    
    def get_shop_name():
        return SystemSettings.get_setting('shop_name', 'Battery Repair Service')
    
    # Get materials used for this battery
    materials_used = BatteryMaterialUsage.query.filter_by(battery_id=battery.id).all()
    
    # Calculate total material cost
    total_material_cost = sum(material.total_cost for material in materials_used)
    
    # Calculate grand total including service, pickup, and materials
    grand_total = (battery.service_price or 0) + (battery.pickup_charge if battery.is_pickup else 0) + total_material_cost
    
    # Check if print parameter is passed
    auto_print = request.args.get('print') == '1'
    
    return render_template('bill.html', 
                         battery=battery, 
                         get_shop_name=get_shop_name, 
                         auto_print=auto_print,
                         materials_used=materials_used,
                         total_material_cost=total_material_cost,
                         grand_total=grand_total)

@main_bp.route('/export/csv')
@login_required
def export_csv():
    try:
        batteries = Battery.query.join(Customer).all()
        
        output = io.StringIO()
        writer = csv.writer(output)
        
        # Write header
        writer.writerow([
            'Battery ID', 'Customer Name', 'Mobile', 'Battery Type', 
            'Voltage', 'Capacity', 'Status', 'Inward Date', 
            'Service Price', 'Last Updated'
        ])
        
        # Write data
        for battery in batteries:
            last_update = battery.status_history[-1].updated_at if battery.status_history else battery.inward_date
            writer.writerow([
                battery.battery_id,
                battery.customer.name,
                battery.customer.mobile,
                battery.battery_type,
                battery.voltage,
                battery.capacity,
                battery.status,
                battery.inward_date.strftime('%Y-%m-%d %H:%M'),
                battery.service_price,
                last_update.strftime('%Y-%m-%d %H:%M')
            ])
        
        output.seek(0)
        
        response = make_response(output.getvalue())
        response.headers['Content-Disposition'] = f'attachment; filename=battery_records_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'
        response.headers['Content-type'] = 'text/csv'
        
        return response
        
    except Exception as e:
        flash(f'Error exporting data: {str(e)}', 'error')
        return redirect(url_for('main.dashboard'))

@main_bp.route('/battery/<int:battery_id>/details')
@login_required
def battery_details(battery_id):
    battery = Battery.query.get_or_404(battery_id)
    notes = BatteryStaffNote.query.filter_by(battery_id=battery.id).order_by(BatteryStaffNote.created_at.desc()).all()
    return render_template('battery_details.html', battery=battery, notes=notes)

@main_bp.route('/battery/<int:battery_id>/add_note', methods=['POST'])
@login_required
def add_staff_note(battery_id):
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can add notes.', 'error')
        return redirect(url_for('main.dashboard'))
    
    battery = Battery.query.get_or_404(battery_id)
    note_text = request.form.get('note')
    note_type = request.form.get('note_type', 'followup')
    
    if not note_text:
        flash('Note cannot be empty.', 'error')
        return redirect(url_for('main.battery_details', battery_id=battery_id))
    
    try:
        note = BatteryStaffNote()
        note.battery_id = battery.id
        note.note = note_text
        note.note_type = note_type
        note.created_by = current_user.id
        db.session.add(note)
        db.session.commit()
        flash('Note added successfully.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error adding note: {str(e)}', 'error')
    
    return redirect(url_for('main.battery_details', battery_id=battery_id))

@main_bp.route('/battery/<int:battery_id>/mark_delivered', methods=['POST'])
@login_required
def mark_battery_delivered(battery_id):
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can mark batteries as delivered.', 'error')
        return redirect(url_for('main.dashboard'))
    
    battery = Battery.query.get_or_404(battery_id)
    
    if battery.status != 'Ready':
        flash('Only batteries with Ready status can be marked as delivered.', 'error')
        return redirect(url_for('main.search'))
    
    delivery_type = request.form.get('delivery_type', 'delivered')  # delivered or returned
    comments = request.form.get('comments', '')
    
    try:
        battery.status = 'Delivered' if delivery_type == 'delivered' else 'Returned'
        
        # Set warranty start date when delivered (if warranty is enabled and not already set)
        warranty_enabled = SystemSettings.get_setting('warranty_enabled', 'true').lower() == 'true'
        if warranty_enabled and delivery_type == 'delivered' and not battery.warranty_start_date:
            battery.warranty_start_date = get_indian_now()
        
        # Add status history
        status_history = BatteryStatusHistory()
        status_history.battery_id = battery.id
        status_history.status = battery.status
        status_history.comments = comments
        status_history.updated_by = current_user.id
        db.session.add(status_history)
        db.session.commit()
        
        flash(f'Battery {battery.battery_id} marked as {battery.status.lower()}.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error updating battery status: {str(e)}', 'error')
    
    return redirect(url_for('main.search'))


@main_bp.route('/battery/<int:battery_id>/deliver_and_bill', methods=['POST'])
@login_required
def deliver_and_bill(battery_id):
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can deliver batteries.', 'error')
        return redirect(url_for('main.dashboard'))
    
    battery = Battery.query.get_or_404(battery_id)
    
    if battery.status != 'Ready':
        flash('Only batteries with Ready status can be delivered.', 'error')
        return redirect(url_for('main.finished_batteries'))
    
    # Check if there are any materials used which might justify zero service charge
    materials_used = BatteryMaterialUsage.query.filter_by(battery_id=battery.id).all()
    total_material_cost = sum(material.total_cost for material in materials_used)
    
    # Allow delivery if: warranty repair, or has material costs, or user explicitly allows zero charge
    has_any_charges = (battery.service_price > 0 or battery.pickup_charge > 0 or total_material_cost > 0)
    
    if not has_any_charges:
        # For now, allow all batteries to be delivered regardless of charges
        # This enables warranty billing and zero-charge services
        pass  # Remove the restriction
    
    delivery_type = request.form.get('delivery_type', 'delivered')  # delivered or returned
    comments = request.form.get('comments', '')
    
    try:
        battery.status = 'Delivered' if delivery_type == 'delivered' else 'Returned'
        
        # Set warranty start date when delivered (if warranty is enabled and not already set)
        warranty_enabled = SystemSettings.get_setting('warranty_enabled', 'true').lower() == 'true'
        if warranty_enabled and delivery_type == 'delivered' and not battery.warranty_start_date:
            battery.warranty_start_date = get_indian_now()
        
        # Add status history
        status_history = BatteryStatusHistory()
        status_history.battery_id = battery.id
        status_history.status = battery.status
        status_history.comments = comments
        status_history.updated_by = current_user.id
        db.session.add(status_history)
        db.session.commit()
        
        flash(f'Battery {battery.battery_id} marked as {battery.status.lower()}.', 'success')
        
        # Redirect to finished batteries with a special parameter to trigger bill opening
        return redirect(url_for('main.finished_batteries', open_bill=battery.id))
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error updating battery status: {str(e)}', 'error')
        return redirect(url_for('main.finished_batteries'))

@main_bp.route('/delivered_batteries')
@login_required
def delivered_batteries():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can view delivered batteries.', 'error')
        return redirect(url_for('main.dashboard'))
    
    # Get all delivered and returned batteries (excluding not repairable)
    batteries = Battery.query.filter(Battery.status.in_(['Delivered', 'Returned'])).order_by(Battery.inward_date.desc()).all()
    
    return render_template('delivered_batteries.html', batteries=batteries, SystemSettings=SystemSettings)

@main_bp.route('/not_repairable_batteries')
@login_required
def not_repairable_batteries():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can view not repairable batteries.', 'error')
        return redirect(url_for('main.dashboard'))
    
    # Get all not repairable batteries
    batteries = Battery.query.filter_by(status='Not Repairable').order_by(Battery.inward_date.desc()).all()
    
    return render_template('not_repairable_batteries.html', batteries=batteries)

@main_bp.route('/battery/<int:battery_id>/quick_note', methods=['POST'])
@login_required
def add_quick_note(battery_id):
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can add notes.', 'error')
        return redirect(url_for('main.dashboard'))
    
    battery = Battery.query.get_or_404(battery_id)
    note_text = request.form.get('note')
    
    if not note_text:
        flash('Note cannot be empty.', 'error')
        return redirect(request.referrer or url_for('main.dashboard'))
    
    try:
        note = BatteryStaffNote()
        note.battery_id = battery.id
        note.note = note_text
        note.note_type = 'followup'
        note.created_by = current_user.id
        db.session.add(note)
        db.session.commit()
        flash('Note added successfully.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error adding note: {str(e)}', 'error')
    
    return redirect(request.referrer or url_for('main.dashboard'))

@main_bp.route('/battery/<int:battery_id>/reopen_for_warranty', methods=['POST'])
@login_required
def reopen_for_warranty(battery_id):
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can reopen batteries for warranty.', 'error')
        return redirect(url_for('main.dashboard'))
    
    battery = Battery.query.get_or_404(battery_id)
    
    # Check if warranty is enabled
    warranty_enabled = SystemSettings.get_setting('warranty_enabled', 'true').lower() == 'true'
    if not warranty_enabled:
        flash('Warranty system is not enabled.', 'error')
        return redirect(request.referrer or url_for('main.dashboard'))
    
    # Only allow reopening if battery was Ready/Delivered/Returned
    if battery.status not in ['Ready', 'Delivered', 'Returned']:
        flash('Only completed batteries can be reopened for warranty.', 'error')
        return redirect(request.referrer or url_for('main.dashboard'))
    
    warranty_reason = request.form.get('warranty_reason')
    
    if not warranty_reason:
        flash('Warranty reason is required.', 'error')
        return redirect(request.referrer or url_for('main.dashboard'))
    
    try:
        from models import WarrantyRepair, WarrantyStatusHistory, WarrantyStaffNote
        
        # Create new warranty repair entry (separate from original battery)
        warranty_repair = WarrantyRepair()
        warranty_repair.original_battery_id = battery.id
        warranty_repair.warranty_repair_id = WarrantyRepair.generate_warranty_repair_id(battery)
        warranty_repair.customer_id = battery.customer_id
        warranty_repair.battery_type = battery.battery_type
        warranty_repair.voltage = battery.voltage
        warranty_repair.capacity = battery.capacity
        warranty_repair.status = 'Received'
        warranty_repair.warranty_reason = warranty_reason
        warranty_repair.warranty_status = "UNDER_WARRANTY" if battery.is_under_warranty() else "OUT_OF_WARRANTY"
        warranty_repair.technician_decision = 'PENDING'
        
        # Copy pickup info if it was pickup originally
        if battery.is_pickup:
            warranty_repair.is_pickup = True
            
        db.session.add(warranty_repair)
        
        # Update original battery warranty count but keep it in its current status
        battery.warranty_repair_count += 1
        db.session.add(battery)
        
        # Flush to get the warranty_repair.id before creating related records
        db.session.flush()
        
        # Add status history to warranty repair
        warranty_history = WarrantyStatusHistory()
        warranty_history.warranty_repair_id = warranty_repair.id
        warranty_history.status = 'Received'
        warranty_history.comments = f'Created from {battery.battery_id} - {warranty_repair.warranty_status}. Reason: {warranty_reason}'
        warranty_history.updated_by = current_user.id
        db.session.add(warranty_history)
        
        # Add a warranty note
        warranty_note = WarrantyStaffNote()
        warranty_note.warranty_repair_id = warranty_repair.id
        warranty_note.note = f'WARRANTY CLAIM ({warranty_repair.warranty_status}): {warranty_reason}'
        warranty_note.note_type = 'issue'
        warranty_note.created_by = current_user.id
        db.session.add(warranty_note)
        
        db.session.commit()
        flash(f'Warranty repair {warranty_repair.warranty_repair_id} created for battery {battery.battery_id} ({warranty_repair.warranty_status}). Original battery remains in {battery.status} status.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error creating warranty repair: {str(e)}', 'error')
    
    return redirect(request.referrer or url_for('main.dashboard'))

# WARRANTY MANAGEMENT ROUTES

@main_bp.route('/warranty_repairs')
@login_required
def warranty_repairs():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can view warranty repairs.', 'error')
        return redirect(url_for('main.dashboard'))
    
    from models import WarrantyRepair
    
    # Get all warranty repairs with pagination
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', '')
    
    query = WarrantyRepair.query.join(Customer)
    
    if status_filter:
        query = query.filter(WarrantyRepair.status == status_filter)
    
    warranty_repairs = query.order_by(WarrantyRepair.inward_date.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    
    # Get all unique statuses for filter dropdown
    all_statuses = db.session.query(WarrantyRepair.status).distinct().all()
    statuses = [status[0] for status in all_statuses]
    
    return render_template('warranty_repairs.html', 
                         warranty_repairs=warranty_repairs, 
                         statuses=statuses, 
                         current_status=status_filter)

@main_bp.route('/warranty_technician_panel')
@login_required
def warranty_technician_panel():
    from models import WarrantyRepair
    
    # Get pending and in-progress warranty repairs
    pending_warranty_repairs = WarrantyRepair.query.filter(
        WarrantyRepair.status.in_(['Received', 'Pending'])
    ).order_by(WarrantyRepair.inward_date.asc()).all()
    
    return render_template('warranty_technician_panel.html', 
                         pending_warranty_repairs=pending_warranty_repairs)

@main_bp.route('/warranty_repair/update_status', methods=['POST'])
@login_required
def update_warranty_status():
    if current_user.role not in ['technician', 'admin']:
        flash('Access denied. Only technicians and admin can update warranty statuses.', 'error')
        return redirect(url_for('main.dashboard'))
    
    from models import WarrantyRepair, WarrantyStatusHistory, WarrantyStaffNote
    
    warranty_repair_id = request.form.get('warranty_repair_id')
    new_status = request.form.get('status')
    comments = request.form.get('comments', '')
    service_price = request.form.get('service_price', 0)
    warranty_applicable = request.form.get('warranty_applicable')
    
    try:
        warranty_repair = WarrantyRepair.query.get_or_404(warranty_repair_id)
        warranty_repair.status = new_status
        warranty_decision = ""
        
        # Handle technician decision on warranty pricing
        if warranty_applicable == 'yes':
            # Free warranty repair
            warranty_repair.service_price = 0.0
            warranty_repair.technician_decision = 'APPROVED_FREE'
            warranty_decision = "Technician approved free warranty repair"
        elif warranty_applicable == 'no':
            # Charged warranty repair
            if service_price:
                warranty_repair.service_price = float(service_price)
            warranty_repair.technician_decision = 'CHARGED'
            warranty_decision = f"Technician determined warranty not applicable - Charged: ₹{service_price}"
        else:
            # No warranty decision made, just update price if provided
            if service_price:
                warranty_repair.service_price = float(service_price)
            warranty_decision = "Warranty decision pending"
        
        # Add warranty decision to comments
        if comments:
            comments += f" | {warranty_decision}"
        else:
            comments = warranty_decision
        
        # Update the warranty repair record first
        db.session.add(warranty_repair)
        db.session.flush()  # Ensure warranty_repair.id is available
        
        # Add status history
        warranty_history = WarrantyStatusHistory()
        warranty_history.warranty_repair_id = warranty_repair.id
        warranty_history.status = new_status
        warranty_history.comments = comments
        warranty_history.updated_by = current_user.id
        db.session.add(warranty_history)
        
        # Add warranty decision note
        if warranty_applicable:
            warranty_note = WarrantyStaffNote()
            warranty_note.warranty_repair_id = warranty_repair.id
            warranty_note.note = warranty_decision
            warranty_note.note_type = 'resolved' if warranty_applicable == 'yes' else 'issue'
            warranty_note.created_by = current_user.id
            db.session.add(warranty_note)
        
        db.session.commit()
        
        flash(f'Warranty repair {warranty_repair.warranty_repair_id} status updated to {new_status}.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error updating warranty repair status: {str(e)}', 'error')
    
    return redirect(url_for('main.warranty_technician_panel'))

@main_bp.route('/warranty_repair/deliver/<int:warranty_repair_id>', methods=['POST'])
@login_required
def deliver_warranty_repair(warranty_repair_id):
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can deliver warranty repairs.', 'error')
        return redirect(url_for('main.dashboard'))
    
    from models import WarrantyRepair, WarrantyStatusHistory
    
    try:
        warranty_repair = WarrantyRepair.query.get_or_404(warranty_repair_id)
        
        if warranty_repair.status != 'Ready':
            flash('Warranty repair must be in Ready status to deliver.', 'error')
            return redirect(request.referrer or url_for('main.warranty_repairs'))
        
        # Update status to Delivered
        warranty_repair.status = 'Delivered'
        warranty_repair.delivery_date = datetime.now()
        
        # Add status history
        warranty_history = WarrantyStatusHistory()
        warranty_history.warranty_repair_id = warranty_repair.id
        warranty_history.status = 'Delivered'
        warranty_history.comments = f'Warranty repair delivered - {warranty_repair.technician_decision or "Standard delivery"}'
        warranty_history.updated_by = current_user.id
        db.session.add(warranty_history)
        
        db.session.commit()
        
        flash(f'Warranty repair {warranty_repair.warranty_repair_id} has been delivered successfully.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error delivering warranty repair: {str(e)}', 'error')
    
    return redirect(request.referrer or url_for('main.warranty_repairs'))

@main_bp.route('/warranty_repair/bill/<int:warranty_repair_id>')
@login_required
def warranty_bill(warranty_repair_id):
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can view warranty bills.', 'error')
        return redirect(url_for('main.dashboard'))
    
    from models import WarrantyRepair
    
    warranty_repair = WarrantyRepair.query.get_or_404(warranty_repair_id)
    
    if warranty_repair.status not in ['Ready', 'Delivered']:
        flash('Warranty repair must be Ready or Delivered to generate bill.', 'error')
        return redirect(url_for('main.warranty_repairs'))
    
    return render_template('warranty_bill.html', warranty_repair=warranty_repair)

@main_bp.route('/delivered_warranty_repairs')
@login_required
def delivered_warranty_repairs():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can view delivered warranty repairs.', 'error')
        return redirect(url_for('main.dashboard'))
    
    from models import WarrantyRepair
    
    # Get all delivered warranty repairs with pagination
    page = request.args.get('page', 1, type=int)
    
    warranty_repairs = WarrantyRepair.query.join(Customer).filter(
        WarrantyRepair.status == 'Delivered'
    ).order_by(WarrantyRepair.delivery_date.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    
    # Calculate total warranty revenue (only charged repairs)
    total_warranty_revenue = db.session.query(func.sum(WarrantyRepair.service_price)).filter(
        WarrantyRepair.status == 'Delivered',
        WarrantyRepair.service_price > 0
    ).scalar() or 0
    
    # Count free warranty repairs
    free_warranty_count = db.session.query(WarrantyRepair).filter(
        WarrantyRepair.status == 'Delivered',
        WarrantyRepair.service_price == 0
    ).count()
    
    return render_template('delivered_warranty_repairs.html', 
                         warranty_repairs=warranty_repairs,
                         total_warranty_revenue=total_warranty_revenue,
                         free_warranty_count=free_warranty_count)

@main_bp.route('/all_batteries')
@login_required
def all_batteries():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can view all batteries.', 'error')
        return redirect(url_for('main.dashboard'))
    
    # Get all batteries with pagination
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', '')
    
    query = Battery.query.join(Customer)
    
    if status_filter:
        query = query.filter(Battery.status == status_filter)
    
    batteries = query.order_by(Battery.inward_date.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    
    # Get all unique statuses for filter dropdown
    all_statuses = db.session.query(Battery.status).distinct().all()
    statuses = [status[0] for status in all_statuses]
    
    return render_template('all_batteries.html', 
                         batteries=batteries, 
                         statuses=statuses, 
                         current_status=status_filter)

@main_bp.route('/all_bills')
@login_required
def all_bills():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can view all bills.', 'error')
        return redirect(url_for('main.dashboard'))
    
    # Get all batteries that have bills (service_price > 0)
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', '')
    
    query = Battery.query.join(Customer).filter(Battery.service_price > 0)
    
    if status_filter:
        query = query.filter(Battery.status == status_filter)
    
    batteries = query.order_by(Battery.inward_date.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    
    # Get all unique statuses for filter dropdown
    all_statuses = db.session.query(Battery.status).filter(Battery.service_price > 0).distinct().all()
    statuses = [status[0] for status in all_statuses]
    
    # Calculate total revenue from all bills (original system only)
    total_service_revenue = db.session.query(func.sum(Battery.service_price)).filter(
        Battery.service_price > 0
    ).scalar() or 0
    total_pickup_revenue = db.session.query(func.sum(Battery.pickup_charge)).filter(
        Battery.is_pickup == True
    ).scalar() or 0
    total_revenue = total_service_revenue + total_pickup_revenue
    
    return render_template('all_bills.html', 
                         batteries=batteries, 
                         statuses=statuses, 
                         current_status=status_filter,
                         total_revenue=total_revenue)

# Admin routes
@main_bp.route('/admin/users')
@login_required
def admin_users():
    if current_user.role != 'admin':
        flash('Access denied. Admin access required.', 'error')
        return redirect(url_for('main.dashboard'))
    
    users = User.query.all()
    return render_template('admin/users.html', users=users)

@main_bp.route('/admin/users/add', methods=['GET', 'POST'])
@login_required
def admin_add_user():
    if current_user.role != 'admin':
        flash('Access denied. Admin access required.', 'error')
        return redirect(url_for('main.dashboard'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        full_name = request.form.get('full_name')
        role = request.form.get('role')
        password = request.form.get('password')
        
        if not all([username, full_name, role, password]):
            flash('All fields are required.', 'error')
            return render_template('admin/add_user.html')
        
        if User.query.filter_by(username=username).first():
            flash('Username already exists.', 'error')
            return render_template('admin/add_user.html')
        
        try:
            user = User()
            user.username = username
            user.full_name = full_name
            user.role = role
            if password:
                user.password_hash = generate_password_hash(password)
            db.session.add(user)
            db.session.commit()
            flash(f'User {username} created successfully.', 'success')
            return redirect(url_for('main.admin_users'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error creating user: {str(e)}', 'error')
    
    return render_template('admin/add_user.html')

@main_bp.route('/admin/users/<int:user_id>/toggle', methods=['POST'])
@login_required
def admin_toggle_user(user_id):
    if current_user.role != 'admin':
        flash('Access denied.', 'error')
        return redirect(url_for('main.dashboard'))
    
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('Cannot deactivate your own account.', 'error')
        return redirect(url_for('main.admin_users'))
    
    user.active = not user.active
    try:
        db.session.commit()
        status = 'activated' if user.active else 'deactivated'
        flash(f'User {user.username} has been {status}.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error updating user: {str(e)}', 'error')
    
    return redirect(url_for('main.admin_users'))

@main_bp.route('/admin/users/<int:user_id>/delete', methods=['POST'])
@login_required
def admin_delete_user(user_id):
    if current_user.role != 'admin':
        flash('Access denied.', 'error')
        return redirect(url_for('main.dashboard'))
    
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('Cannot delete your own account.', 'error')
        return redirect(url_for('main.admin_users'))
    
    if user.active:
        flash('Cannot delete active users. Please deactivate the user first.', 'error')
        return redirect(url_for('main.admin_users'))
    
    try:
        # Check if user has any associated records
        has_status_updates = BatteryStatusHistory.query.filter_by(updated_by=user.id).first()
        has_staff_notes = BatteryStaffNote.query.filter_by(created_by=user.id).first()
        has_stock_transactions = StockTransaction.query.filter_by(created_by=user.id).first()
        has_material_usage = BatteryMaterialUsage.query.filter_by(used_by=user.id).first()
        
        if has_status_updates or has_staff_notes or has_stock_transactions or has_material_usage:
            flash(f'Cannot delete user {user.username}. User has associated records in the system. Consider keeping the user deactivated instead.', 'warning')
            return redirect(url_for('main.admin_users'))
        
        username = user.username
        db.session.delete(user)
        db.session.commit()
        flash(f'User {username} has been permanently deleted.', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting user: {str(e)}', 'error')
    
    return redirect(url_for('main.admin_users'))

@main_bp.route('/admin/settings', methods=['GET', 'POST'])
@login_required
def admin_settings():
    if current_user.role != 'admin':
        flash('Access denied. Admin access required.', 'error')
        return redirect(url_for('main.dashboard'))
    
    if request.method == 'POST':
        shop_name = request.form.get('shop_name')
        battery_prefix = request.form.get('battery_id_prefix')
        battery_start = request.form.get('battery_id_start')
        battery_padding = request.form.get('battery_id_padding')
        
        try:
            # Get warranty settings
            warranty_period = request.form.get('warranty_period_months', '12')
            warranty_enabled = 'warranty_enabled' in request.form
            
            SystemSettings.set_setting('shop_name', shop_name)
            SystemSettings.set_setting('battery_id_prefix', battery_prefix)
            SystemSettings.set_setting('battery_id_start', battery_start)
            SystemSettings.set_setting('battery_id_padding', battery_padding)
            SystemSettings.set_setting('warranty_period_months', warranty_period)
            SystemSettings.set_setting('warranty_enabled', 'true' if warranty_enabled else 'false')
            db.session.commit()
            flash('Settings updated successfully.', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating settings: {str(e)}', 'error')
    
    settings = {
        'shop_name': SystemSettings.get_setting('shop_name', 'Battery Repair Service'),
        'battery_id_prefix': SystemSettings.get_setting('battery_id_prefix', 'BAT'),
        'battery_id_start': SystemSettings.get_setting('battery_id_start', '1'),
        'battery_id_padding': SystemSettings.get_setting('battery_id_padding', '4'),
        'warranty_period_months': SystemSettings.get_setting('warranty_period_months', '12'),
        'warranty_enabled': SystemSettings.get_setting('warranty_enabled', 'true').lower() == 'true'
    }
    
    return render_template('admin/settings.html', settings=settings)

@main_bp.route('/admin/email-settings', methods=['GET', 'POST'])
@login_required
def admin_email_settings():
    if current_user.role != 'admin':
        flash('Access denied. Admin access required.', 'error')
        return redirect(url_for('main.dashboard'))
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'save_settings':
            # Save email configuration
            backup_enabled = 'backup_email_enabled' in request.form
            sender_email = request.form.get('backup_email_sender', '').strip()
            sender_password = request.form.get('backup_email_password', '').strip()
            recipient_email = request.form.get('backup_email_recipient', '').strip()
            schedule_time = request.form.get('backup_schedule_time', '02:00')
            frequency = request.form.get('backup_frequency', 'daily')
            
            try:
                SystemSettings.set_setting('backup_email_enabled', 'true' if backup_enabled else 'false')
                SystemSettings.set_setting('backup_email_sender', sender_email)
                SystemSettings.set_setting('backup_email_password', sender_password)
                SystemSettings.set_setting('backup_email_recipient', recipient_email)
                SystemSettings.set_setting('backup_schedule_time', schedule_time)
                SystemSettings.set_setting('backup_frequency', frequency)
                db.session.commit()
                
                # Restart scheduler with new settings
                from email_service import backup_scheduler
                backup_scheduler.restart_scheduler()
                
                flash('Email backup settings updated successfully!', 'success')
            except Exception as e:
                db.session.rollback()
                flash(f'Error updating email settings: {str(e)}', 'error')
        
        elif action == 'test_email':
            # Test email configuration
            from email_service import EmailService
            email_service = EmailService()
            test_recipient = request.form.get('test_recipient', '').strip()
            
            success, message = email_service.test_email_configuration(test_recipient)
            if success:
                flash(f'✓ {message}', 'success')
            else:
                flash(f'✗ {message}', 'error')
        
        elif action == 'send_backup_now':
            # Send backup immediately
            try:
                from email_service import EmailService
                email_service = EmailService()
                email_service.create_and_send_backup()
                flash('Backup email sent successfully!', 'success')
            except Exception as e:
                flash(f'Error sending backup: {str(e)}', 'error')
    
    # Get current settings
    settings = {
        'backup_email_enabled': SystemSettings.get_setting('backup_email_enabled', 'false').lower() == 'true',
        'backup_email_sender': SystemSettings.get_setting('backup_email_sender', ''),
        'backup_email_recipient': SystemSettings.get_setting('backup_email_recipient', ''),
        'backup_schedule_time': SystemSettings.get_setting('backup_schedule_time', '02:00'),
        'backup_frequency': SystemSettings.get_setting('backup_frequency', 'daily'),
        'last_backup_sent': SystemSettings.get_setting('last_backup_email_sent', '')
    }
    
    return render_template('admin/email_settings.html', settings=settings)

@main_bp.route('/admin/backup')
@login_required
def admin_backup():
    if current_user.role not in ['admin', 'shop_staff']:
        flash('Access denied. Admin or staff access required.', 'error')
        return redirect(url_for('main.dashboard'))
    
    try:
        # Create comprehensive backup data including inventory
        backup_data = {
            'timestamp': datetime.now().isoformat(),
            'users': [],
            'customers': [],
            'batteries': [],
            'status_history': [],
            'settings': [],
            'inventory_items': [],
            'stock_transactions': [],
            'material_usage': []
        }
        
        # Export users (without passwords for security)
        for user in User.query.all():
            backup_data['users'].append({
                'username': user.username,
                'full_name': user.full_name,
                'role': user.role,
                'created_at': user.created_at.isoformat() if user.created_at else None,
                'active': user.active
            })
        
        # Export customers
        for customer in Customer.query.all():
            backup_data['customers'].append({
                'id': customer.id,
                'name': customer.name,
                'mobile': customer.mobile,
                'created_at': customer.created_at.isoformat() if customer.created_at else None
            })
        
        # Export batteries
        for battery in Battery.query.all():
            backup_data['batteries'].append({
                'id': battery.id,
                'battery_id': battery.battery_id,
                'customer_id': battery.customer_id,
                'battery_type': battery.battery_type,
                'voltage': battery.voltage,
                'capacity': battery.capacity,
                'status': battery.status,
                'inward_date': battery.inward_date.isoformat() if battery.inward_date else None,
                'service_price': battery.service_price
            })
        
        # Export status history
        for history in BatteryStatusHistory.query.all():
            backup_data['status_history'].append({
                'id': history.id,
                'battery_id': history.battery_id,
                'status': history.status,
                'comments': history.comments,
                'updated_by': history.updated_by,
                'updated_at': history.updated_at.isoformat() if history.updated_at else None
            })
        
        # Export settings
        for setting in SystemSettings.query.all():
            backup_data['settings'].append({
                'setting_key': setting.setting_key,
                'setting_value': setting.setting_value,
                'updated_at': setting.updated_at.isoformat() if setting.updated_at else None
            })
        
        # Export inventory items
        for item in InventoryItem.query.all():
            backup_data['inventory_items'].append({
                'id': item.id,
                'item_name': item.item_name,
                'item_code': item.item_code,
                'category': item.category,
                'unit': item.unit,
                'current_stock': float(item.current_stock),
                'minimum_stock': float(item.minimum_stock),
                'unit_cost': float(item.unit_cost),
                'supplier': item.supplier,
                'created_at': item.created_at.isoformat() if item.created_at else None,
                'last_updated': item.last_updated.isoformat() if item.last_updated else None,
                'active': item.active
            })
        
        # Export stock transactions
        for transaction in StockTransaction.query.all():
            backup_data['stock_transactions'].append({
                'id': transaction.id,
                'inventory_item_id': transaction.inventory_item_id,
                'transaction_type': transaction.transaction_type,
                'quantity': float(transaction.quantity),
                'unit_cost': float(transaction.unit_cost),
                'total_cost': float(transaction.total_cost),
                'reference_id': transaction.reference_id,
                'notes': transaction.notes,
                'created_by': transaction.created_by,
                'created_at': transaction.created_at.isoformat() if transaction.created_at else None
            })
        
        # Export material usage
        for usage in BatteryMaterialUsage.query.all():
            backup_data['material_usage'].append({
                'id': usage.id,
                'battery_id': usage.battery_id,
                'inventory_item_id': usage.inventory_item_id,
                'quantity_used': float(usage.quantity_used),
                'unit_cost': float(usage.unit_cost),
                'total_cost': float(usage.total_cost),
                'used_by': usage.used_by,
                'used_at': usage.used_at.isoformat() if usage.used_at else None,
                'notes': usage.notes
            })
        
        # Create JSON response
        backup_json = json.dumps(backup_data, indent=2)
        
        response = make_response(backup_json)
        response.headers['Content-Disposition'] = f'attachment; filename=battery_erp_backup_{datetime.now().strftime("%Y%m%d_%H%M%S")}.erpbkp'
        response.headers['Content-Type'] = 'application/octet-stream'
        
        return response
        
    except Exception as e:
        flash(f'Error creating backup: {str(e)}', 'error')
        return redirect(url_for('main.dashboard'))

@main_bp.route('/admin/restore', methods=['GET', 'POST'])
@login_required
def admin_restore():
    if current_user.role != 'admin':
        flash('Access denied. Admin access required.', 'error')
        return redirect(url_for('main.dashboard'))
    
    if request.method == 'POST':
        if 'backup_file' not in request.files:
            flash('No file selected.', 'error')
            return render_template('admin/restore.html')
        
        file = request.files['backup_file']
        if file.filename == '':
            flash('No file selected.', 'error')
            return render_template('admin/restore.html')
        
        if file and file.filename and file.filename.endswith('.erpbkp'):
            try:
                backup_data = json.loads(file.read().decode('utf-8'))
                
                # Clear existing data (be careful!)
                confirm = request.form.get('confirm_restore')
                if confirm != 'CONFIRM':
                    flash('Please type "CONFIRM" to proceed with restore.', 'error')
                    return render_template('admin/restore.html')
                
                # Implement actual restore functionality
                try:
                    # Backup current admin user before clearing data
                    admin_user_backup = {
                        'username': current_user.username,
                        'password_hash': current_user.password_hash,
                        'role': current_user.role,
                        'full_name': current_user.full_name
                    }
                    
                    # Clear existing data (preserve current admin)
                    try:
                        BatteryStaffNote.query.delete()
                    except:
                        pass  # Skip if table doesn't exist
                    BatteryMaterialUsage.query.delete()
                    StockTransaction.query.delete()
                    InventoryItem.query.delete()
                    BatteryStatusHistory.query.delete()
                    Battery.query.delete()
                    Customer.query.delete()
                    SystemSettings.query.delete()
                    # Don't delete current admin user
                    User.query.filter(User.id != current_user.id).delete()
                    
                    db.session.commit()
                    
                    # Restore customers
                    customer_id_mapping = {}
                    for customer_data in backup_data.get('customers', []):
                        customer = Customer()
                        customer.name = customer_data['name']
                        customer.mobile = customer_data['mobile']
                        if customer_data.get('created_at'):
                            customer.created_at = datetime.fromisoformat(customer_data['created_at'])
                        db.session.add(customer)
                        db.session.flush()
                        customer_id_mapping[customer_data['id']] = customer.id
                    
                    # Restore batteries
                    battery_id_mapping = {}
                    for battery_data in backup_data.get('batteries', []):
                        battery = Battery()
                        battery.battery_id = battery_data['battery_id']
                        battery.customer_id = customer_id_mapping.get(battery_data['customer_id'])
                        battery.battery_type = battery_data['battery_type']
                        battery.voltage = battery_data['voltage']
                        battery.capacity = battery_data['capacity']
                        battery.status = battery_data['status']
                        battery.service_price = battery_data.get('service_price', 0.0)
                        battery.pickup_charge = battery_data.get('pickup_charge', 0.0)
                        # Note: is_warranty_repair field removed in favor of separate warranty system
                        battery.warranty_repair_count = battery_data.get('warranty_repair_count', 0)
                        # Skip problem_description and repair_notes as they don't exist in the model
                        if battery_data.get('inward_date'):
                            battery.inward_date = datetime.fromisoformat(battery_data['inward_date'])
                        if battery_data.get('warranty_start_date'):
                            battery.warranty_start_date = datetime.fromisoformat(battery_data['warranty_start_date'])
                        # Skip created_at and updated_at as they don't exist in the Battery model
                        db.session.add(battery)
                        db.session.flush()
                        battery_id_mapping[battery_data['id']] = battery.id
                    
                    # Restore users (except passwords)
                    for user_data in backup_data.get('users', []):
                        if user_data['username'] != current_user.username:  # Don't overwrite current admin
                            user = User()
                            user.username = user_data['username']
                            user.full_name = user_data['full_name']
                            user.role = user_data['role']
                            user.password_hash = generate_password_hash('password123')
                            user.active = user_data.get('active', True)
                            if user_data.get('created_at'):
                                user.created_at = datetime.fromisoformat(user_data['created_at'])
                            db.session.add(user)
                    
                    # Restore status history
                    for history_data in backup_data.get('status_history', []):
                        if battery_id_mapping.get(history_data['battery_id']):
                            history = BatteryStatusHistory()
                            history.battery_id = battery_id_mapping[history_data['battery_id']]
                            history.status = history_data['status']
                            history.comments = history_data.get('comments', '')
                            history.updated_by = current_user.id  # Assign to current admin
                            if history_data.get('updated_at'):
                                history.updated_at = datetime.fromisoformat(history_data['updated_at'])
                            db.session.add(history)
                    
                    # Restore system settings
                    for setting_data in backup_data.get('settings', []):
                        setting = SystemSettings()
                        setting.setting_key = setting_data['setting_key']
                        setting.setting_value = setting_data['setting_value']
                        if setting_data.get('updated_at'):
                            setting.updated_at = datetime.fromisoformat(setting_data['updated_at'])
                        db.session.add(setting)
                    
                    # Restore inventory items
                    inventory_id_mapping = {}
                    for item_data in backup_data.get('inventory_items', []):
                        item = InventoryItem()
                        item.item_name = item_data['item_name']
                        item.item_code = item_data['item_code']
                        item.category = item_data['category']
                        item.unit = item_data['unit']
                        item.current_stock = float(item_data['current_stock'])
                        item.minimum_stock = float(item_data['minimum_stock'])
                        item.unit_cost = float(item_data['unit_cost'])
                        item.supplier = item_data.get('supplier')
                        item.active = item_data.get('active', True)
                        if item_data.get('created_at'):
                            item.created_at = datetime.fromisoformat(item_data['created_at'])
                        if item_data.get('last_updated'):
                            item.last_updated = datetime.fromisoformat(item_data['last_updated'])
                        db.session.add(item)
                        db.session.flush()
                        inventory_id_mapping[item_data['id']] = item.id
                    
                    # Restore stock transactions
                    for trans_data in backup_data.get('stock_transactions', []):
                        if inventory_id_mapping.get(trans_data['inventory_item_id']):
                            transaction = StockTransaction()
                            transaction.inventory_item_id = inventory_id_mapping[trans_data['inventory_item_id']]
                            transaction.transaction_type = trans_data['transaction_type']
                            transaction.quantity = float(trans_data['quantity'])
                            transaction.unit_cost = float(trans_data['unit_cost'])
                            transaction.total_cost = float(trans_data['total_cost'])
                            transaction.reference_id = trans_data.get('reference_id')
                            transaction.notes = trans_data.get('notes')
                            transaction.created_by = current_user.id  # Assign to current admin
                            if trans_data.get('created_at'):
                                transaction.created_at = datetime.fromisoformat(trans_data['created_at'])
                            db.session.add(transaction)
                    
                    # Restore material usage
                    for usage_data in backup_data.get('material_usage', []):
                        if (battery_id_mapping.get(usage_data['battery_id']) and 
                            inventory_id_mapping.get(usage_data['inventory_item_id'])):
                            usage = BatteryMaterialUsage()
                            usage.battery_id = battery_id_mapping[usage_data['battery_id']]
                            usage.inventory_item_id = inventory_id_mapping[usage_data['inventory_item_id']]
                            usage.quantity_used = float(usage_data['quantity_used'])
                            usage.unit_cost = float(usage_data['unit_cost'])
                            usage.total_cost = float(usage_data['total_cost'])
                            usage.used_by = current_user.id  # Assign to current admin
                            usage.notes = usage_data.get('notes')
                            if usage_data.get('used_at'):
                                usage.used_at = datetime.fromisoformat(usage_data['used_at'])
                            db.session.add(usage)
                    
                    # Restore staff notes
                    try:
                        for note_data in backup_data.get('staff_notes', []):
                            if battery_id_mapping.get(note_data['battery_id']):
                                note = BatteryStaffNote()
                                note.battery_id = battery_id_mapping[note_data['battery_id']]
                                note.note_type = note_data.get('note_type', 'general')
                                note.note = note_data.get('note_text', note_data.get('note', ''))
                                note.created_by = current_user.id  # Assign to current admin
                                if note_data.get('created_at'):
                                    note.created_at = datetime.fromisoformat(note_data['created_at'])
                                db.session.add(note)
                    except Exception:
                        pass  # Skip if staff notes table doesn't exist
                    
                    db.session.commit()
                    flash('Data restored successfully including inventory! Note: Restored user passwords have been reset to "password123".', 'success')
                    return redirect(url_for('main.dashboard'))
                    
                except Exception as restore_error:
                    db.session.rollback()
                    flash(f'Error during restore: {str(restore_error)}', 'error')
                
            except Exception as e:
                flash(f'Error reading backup file: {str(e)}', 'error')
        else:
            flash('Please upload a valid .erpbkp backup file created by this application.', 'error')
    
    return render_template('admin/restore.html')

@main_bp.route('/staff/backup')
@login_required
def staff_backup():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied.', 'error')
        return redirect(url_for('main.dashboard'))
    
    return redirect(url_for('main.admin_backup'))

@main_bp.route('/finished_batteries')
@login_required
def finished_batteries():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. Only staff and admin can view finished batteries.', 'error')
        return redirect(url_for('main.dashboard'))
    
    # Check if we need to open a bill automatically
    open_bill_id = request.args.get('open_bill')
    
    finished = Battery.query.filter_by(status='Ready').order_by(Battery.inward_date.desc()).all()
    
    # Convert batteries to serializable format for JSON in template
    batteries_data = []
    for battery in finished:
        # Calculate material cost for this battery
        material_cost = sum(usage.total_cost for usage in battery.materials_used)
        total_price = (battery.service_price or 0) + (battery.pickup_charge or 0) + material_cost
        
        batteries_data.append({
            'id': battery.id,
            'battery_id': battery.battery_id,
            'customer_name': battery.customer.name,
            'customer_mobile': battery.customer.mobile,
            'battery_type': battery.battery_type,
            'voltage': battery.voltage,
            'capacity': battery.capacity,
            'status': battery.status,
            'service_price': float(battery.service_price or 0),
            'pickup_charge': float(battery.pickup_charge or 0),
            'material_cost': float(material_cost),
            'total_price': float(total_price),
            'is_pickup': battery.is_pickup,
            'inward_date': battery.inward_date.strftime('%Y-%m-%d %H:%M:%S') if battery.inward_date else ''
        })
    
    return render_template('finished_batteries.html', batteries=finished, batteries_data=batteries_data, open_bill_id=open_bill_id)

@main_bp.route('/reports/monthly')
@login_required
def monthly_report():
    from sqlalchemy import func, extract
    
    # Get current month data
    current_month = datetime.now().month
    current_year = datetime.now().year
    
    monthly_batteries = Battery.query.filter(
        extract('month', Battery.inward_date) == current_month,
        extract('year', Battery.inward_date) == current_year
    ).all()
    
    monthly_completed = Battery.query.filter(
        Battery.status.in_(['Delivered', 'Returned']),
        extract('month', Battery.inward_date) == current_month,
        extract('year', Battery.inward_date) == current_year
    ).count()
    
    # Calculate revenue from delivered/returned batteries (original system only)
    monthly_service_revenue = db.session.query(func.sum(Battery.service_price)).filter(
        Battery.status.in_(['Delivered', 'Returned']),
        extract('month', Battery.inward_date) == current_month,
        extract('year', Battery.inward_date) == current_year
    ).scalar() or 0
    
    monthly_pickup_revenue = db.session.query(func.sum(Battery.pickup_charge)).filter(
        Battery.status.in_(['Delivered', 'Returned']),
        Battery.is_pickup == True,
        extract('month', Battery.inward_date) == current_month,
        extract('year', Battery.inward_date) == current_year
    ).scalar() or 0
    
    # Add warranty repair revenue to monthly total
    from models import WarrantyRepair
    monthly_warranty_service = db.session.query(func.sum(WarrantyRepair.service_price)).filter(
        WarrantyRepair.status == 'Delivered',
        WarrantyRepair.service_price > 0,
        extract('month', WarrantyRepair.inward_date) == current_month,
        extract('year', WarrantyRepair.inward_date) == current_year
    ).scalar() or 0
    
    monthly_warranty_pickup = db.session.query(func.sum(WarrantyRepair.pickup_charge)).filter(
        WarrantyRepair.status == 'Delivered',
        WarrantyRepair.is_pickup == True,
        extract('month', WarrantyRepair.inward_date) == current_month,
        extract('year', WarrantyRepair.inward_date) == current_year
    ).scalar() or 0
    
    monthly_revenue = monthly_service_revenue + monthly_pickup_revenue + monthly_warranty_service + monthly_warranty_pickup
    
    return render_template('reports/monthly.html', 
                         batteries=monthly_batteries,
                         completed_count=monthly_completed,
                         total_revenue=float(monthly_revenue),
                         month_name=datetime.now().strftime('%B %Y'))

@main_bp.route('/reports/yearly')
@login_required
def yearly_report():
    from sqlalchemy import func, extract
    
    # Get current year data
    current_year = datetime.now().year
    
    yearly_batteries = Battery.query.filter(
        extract('year', Battery.inward_date) == current_year
    ).all()
    
    yearly_completed = Battery.query.filter(
        Battery.status.in_(['Delivered', 'Returned']),
        extract('year', Battery.inward_date) == current_year
    ).count()
    
    # Calculate yearly revenue from delivered/returned batteries (original system only)
    yearly_service_revenue = db.session.query(func.sum(Battery.service_price)).filter(
        Battery.status.in_(['Delivered', 'Returned']),
        extract('year', Battery.inward_date) == current_year
    ).scalar() or 0
    
    yearly_pickup_revenue = db.session.query(func.sum(Battery.pickup_charge)).filter(
        Battery.status.in_(['Delivered', 'Returned']),
        Battery.is_pickup == True,
        extract('year', Battery.inward_date) == current_year
    ).scalar() or 0
    
    # Add warranty repair revenue to yearly total
    from models import WarrantyRepair
    yearly_warranty_service = db.session.query(func.sum(WarrantyRepair.service_price)).filter(
        WarrantyRepair.status == 'Delivered',
        WarrantyRepair.service_price > 0,
        extract('year', WarrantyRepair.inward_date) == current_year
    ).scalar() or 0
    
    yearly_warranty_pickup = db.session.query(func.sum(WarrantyRepair.pickup_charge)).filter(
        WarrantyRepair.status == 'Delivered',
        WarrantyRepair.is_pickup == True,
        extract('year', WarrantyRepair.inward_date) == current_year
    ).scalar() or 0
    
    yearly_revenue = yearly_service_revenue + yearly_pickup_revenue + yearly_warranty_service + yearly_warranty_pickup
    
    # Get monthly breakdown
    monthly_breakdown = []
    for month in range(1, 13):
        # Calculate monthly revenue from delivered/returned batteries (original system only)
        month_service_revenue = db.session.query(func.sum(Battery.service_price)).filter(
            Battery.status.in_(['Delivered', 'Returned']),
            extract('month', Battery.inward_date) == month,
            extract('year', Battery.inward_date) == current_year
        ).scalar() or 0
        
        month_pickup_revenue = db.session.query(func.sum(Battery.pickup_charge)).filter(
            Battery.status.in_(['Delivered', 'Returned']),
            Battery.is_pickup == True,
            extract('month', Battery.inward_date) == month,
            extract('year', Battery.inward_date) == current_year
        ).scalar() or 0
        
        # Add warranty repair revenue to monthly total
        month_warranty_service = db.session.query(func.sum(WarrantyRepair.service_price)).filter(
            WarrantyRepair.status == 'Delivered',
            WarrantyRepair.service_price > 0,
            extract('month', WarrantyRepair.inward_date) == month,
            extract('year', WarrantyRepair.inward_date) == current_year
        ).scalar() or 0
        
        month_warranty_pickup = db.session.query(func.sum(WarrantyRepair.pickup_charge)).filter(
            WarrantyRepair.status == 'Delivered',
            WarrantyRepair.is_pickup == True,
            extract('month', WarrantyRepair.inward_date) == month,
            extract('year', WarrantyRepair.inward_date) == current_year
        ).scalar() or 0
        
        month_revenue = month_service_revenue + month_pickup_revenue + month_warranty_service + month_warranty_pickup
        
        month_count = Battery.query.filter(
            Battery.status.in_(['Delivered', 'Returned']),
            extract('month', Battery.inward_date) == month,
            extract('year', Battery.inward_date) == current_year
        ).count()
        
        monthly_breakdown.append({
            'month': datetime(current_year, month, 1).strftime('%B'),
            'revenue': float(month_revenue),
            'count': month_count
        })
    
    return render_template('reports/yearly.html', 
                         batteries=yearly_batteries,
                         completed_count=yearly_completed,
                         total_revenue=float(yearly_revenue),
                         year=current_year,
                         monthly_breakdown=monthly_breakdown)

# INVENTORY MANAGEMENT ROUTES

@main_bp.route('/inventory/dashboard')
@login_required
def inventory_dashboard():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. This feature is only available to shop staff and admin.', 'error')
        return redirect(url_for('main.dashboard'))
    
    # Get inventory statistics
    total_items = InventoryItem.query.filter_by(active=True).count()
    low_stock_items = InventoryItem.query.filter(
        InventoryItem.current_stock <= InventoryItem.minimum_stock,
        InventoryItem.active == True
    ).count()
    
    # Get recent transactions
    recent_transactions = StockTransaction.query.order_by(StockTransaction.created_at.desc()).limit(10).all()
    
    # Get categories and their stock values
    categories = db.session.query(
        InventoryItem.category,
        func.sum(InventoryItem.current_stock * InventoryItem.unit_cost).label('total_value')
    ).filter_by(active=True).group_by(InventoryItem.category).all()
    
    return render_template('inventory/dashboard.html',
                         total_items=total_items,
                         low_stock_items=low_stock_items,
                         recent_transactions=recent_transactions,
                         categories=categories)

@main_bp.route('/inventory/items')
@login_required
def inventory_items():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. This feature is only available to shop staff and admin.', 'error')
        return redirect(url_for('main.dashboard'))
    
    items = InventoryItem.query.filter_by(active=True).order_by(InventoryItem.item_name).all()
    return render_template('inventory/items.html', items=items)

@main_bp.route('/inventory/add_item', methods=['GET', 'POST'])
@login_required
def add_inventory_item():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. This feature is only available to shop staff and admin.', 'error')
        return redirect(url_for('main.dashboard'))
    
    if request.method == 'POST':
        item = InventoryItem()
        item.item_name = request.form.get('item_name')
        item.item_code = request.form.get('item_code')
        item.category = request.form.get('category')
        item.unit = request.form.get('unit')
        item.current_stock = float(request.form.get('current_stock', 0))
        item.minimum_stock = float(request.form.get('minimum_stock', 0))
        item.unit_cost = float(request.form.get('unit_cost', 0))
        item.supplier = request.form.get('supplier')
        
        try:
            db.session.add(item)
            db.session.commit()
            flash(f'Inventory item {item.item_name} added successfully!', 'success')
            return redirect(url_for('main.inventory_items'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error adding item: {str(e)}', 'error')
    
    return render_template('inventory/add_item.html')

@main_bp.route('/inventory/purchase', methods=['GET', 'POST'])
@login_required
def purchase_materials():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. This feature is only available to shop staff and admin.', 'error')
        return redirect(url_for('main.dashboard'))
    
    if request.method == 'POST':
        item_id = int(request.form.get('item_id') or '0')
        quantity = float(request.form.get('quantity') or '0')
        unit_cost = float(request.form.get('unit_cost') or '0')
        notes = request.form.get('notes')
        
        item = InventoryItem.query.get_or_404(item_id)
        
        # Create stock transaction
        transaction = StockTransaction()
        transaction.inventory_item_id = item_id
        transaction.transaction_type = 'purchase'
        transaction.quantity = quantity
        transaction.unit_cost = unit_cost
        transaction.total_cost = quantity * unit_cost
        transaction.notes = notes
        transaction.created_by = current_user.id
        
        # Update item stock and cost
        item.current_stock += quantity
        item.unit_cost = unit_cost
        item.last_updated = get_indian_now()
        
        try:
            db.session.add(transaction)
            db.session.commit()
            flash(f'Purchase recorded successfully! Stock updated for {item.item_name}', 'success')
            return redirect(url_for('main.inventory_items'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error recording purchase: {str(e)}', 'error')
    
    items = InventoryItem.query.filter_by(active=True).order_by(InventoryItem.item_name).all()
    return render_template('inventory/purchase.html', items=items)

@main_bp.route('/inventory/transactions')
@login_required
def stock_transactions():
    if current_user.role not in ['shop_staff', 'admin']:
        flash('Access denied. This feature is only available to shop staff and admin.', 'error')
        return redirect(url_for('main.dashboard'))
    
    transactions = StockTransaction.query.order_by(StockTransaction.created_at.desc()).all()
    return render_template('inventory/transactions.html', transactions=transactions)

@main_bp.route('/inventory/use_material', methods=['POST'])
@login_required
def use_material():
    """Record material usage for a battery repair"""
    if current_user.role not in ['technician', 'shop_staff', 'admin']:
        flash('Access denied.', 'error')
        return redirect(url_for('main.dashboard'))
    
    battery_id = int(request.form.get('battery_id') or '0')
    item_id = int(request.form.get('item_id') or '0')
    quantity = float(request.form.get('quantity') or '0')
    notes = request.form.get('notes', '')
    
    battery = Battery.query.get_or_404(battery_id)
    item = InventoryItem.query.get_or_404(item_id)
    
    if item.current_stock < quantity:
        flash(f'Insufficient stock for {item.item_name}. Available: {item.current_stock} {item.unit}', 'error')
        return redirect(request.referrer or url_for('main.technician_panel'))
    
    # Create material usage record
    usage = BatteryMaterialUsage()
    usage.battery_id = battery_id
    usage.inventory_item_id = item_id
    usage.quantity_used = quantity
    usage.unit_cost = item.unit_cost
    usage.total_cost = quantity * item.unit_cost
    usage.used_by = current_user.id
    usage.notes = notes
    
    # Create stock transaction
    transaction = StockTransaction()
    transaction.inventory_item_id = item_id
    transaction.transaction_type = 'usage'
    transaction.quantity = -quantity  # Negative for usage
    transaction.unit_cost = item.unit_cost
    transaction.total_cost = quantity * item.unit_cost
    transaction.reference_id = battery.battery_id
    transaction.notes = f'Used for battery {battery.battery_id}: {notes}'
    transaction.created_by = current_user.id
    
    # Update inventory stock
    item.current_stock -= quantity
    item.last_updated = get_indian_now()
    
    try:
        db.session.add(usage)
        db.session.add(transaction)
        db.session.commit()
        flash(f'Material usage recorded: {quantity} {item.unit} of {item.item_name}', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error recording material usage: {str(e)}', 'error')
    
    return redirect(request.referrer or url_for('main.technician_panel'))
