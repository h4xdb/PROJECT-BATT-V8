import smtplib
import schedule
import time
import threading
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from datetime import datetime, timedelta
from models import SystemSettings, get_indian_now
from app import app, db
import os
import tempfile

logger = logging.getLogger(__name__)

class EmailService:
    def __init__(self):
        self.smtp_server = "smtp.gmail.com"
        self.smtp_port = 587
        
    def get_email_settings(self):
        """Get email configuration from system settings"""
        with app.app_context():
            return {
                'smtp_email': SystemSettings.get_setting('backup_email_sender'),
                'smtp_password': SystemSettings.get_setting('backup_email_password'),
                'recipient_email': SystemSettings.get_setting('backup_email_recipient'),
                'backup_time': SystemSettings.get_setting('backup_schedule_time', '02:00'),
                'backup_enabled': SystemSettings.get_setting('backup_email_enabled', 'false').lower() == 'true',
                'backup_frequency': SystemSettings.get_setting('backup_frequency', 'daily')
            }
    
    def send_email_with_attachment(self, recipient_email, subject, body, attachment_path, attachment_name):
        """Send email with backup file attachment"""
        settings = self.get_email_settings()
        
        if not all([settings['smtp_email'], settings['smtp_password']]):
            logger.error("Email credentials not configured")
            return False
            
        try:
            # Create message
            msg = MIMEMultipart()
            msg['From'] = settings['smtp_email']
            msg['To'] = recipient_email
            msg['Subject'] = subject
            
            # Add body to email
            msg.attach(MIMEText(body, 'plain'))
            
            # Add attachment
            if os.path.exists(attachment_path):
                with open(attachment_path, "rb") as attachment:
                    part = MIMEBase('application', 'octet-stream')
                    part.set_payload(attachment.read())
                
                encoders.encode_base64(part)
                part.add_header(
                    'Content-Disposition',
                    f'attachment; filename= {attachment_name}'
                )
                msg.attach(part)
            
            # Create SMTP session
            server = smtplib.SMTP(self.smtp_server, self.smtp_port)
            server.starttls()  # Enable security
            server.login(settings['smtp_email'], settings['smtp_password'])
            
            # Send email
            text = msg.as_string()
            server.sendmail(settings['smtp_email'], recipient_email, text)
            server.quit()
            
            logger.info(f"Backup email sent successfully to {recipient_email}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to send backup email: {str(e)}")
            return False
    
    def create_and_send_backup(self):
        """Create backup file and send via email"""
        with app.app_context():
            try:
                current_time = get_indian_now()
                logger.info(f"Starting automated backup at {current_time.strftime('%d/%m/%Y %H:%M:%S')} IST")
                
                # Import backup function
                import routes
                
                settings = self.get_email_settings()
                if not settings['backup_enabled']:
                    logger.info("Automated backup email is disabled")
                    return
                
                if not settings['recipient_email']:
                    logger.error("Backup recipient email not configured")
                    return
                
                # Create backup data
                backup_data = routes.create_backup_data()
                
                # Create temporary file
                with tempfile.NamedTemporaryFile(mode='w', suffix='.erpbkp', delete=False) as temp_file:
                    temp_file.write(backup_data)
                    temp_file_path = temp_file.name
                
                # Prepare email content
                current_time = get_indian_now()
                shop_name = SystemSettings.get_setting('shop_name', 'Battery Repair Service')
                filename = f"backup_{shop_name.replace(' ', '_')}_{current_time.strftime('%Y%m%d_%H%M%S')}.erpbkp"
                
                subject = f"Automated Backup - {shop_name} - {current_time.strftime('%d/%m/%Y %H:%M')}"
                body = f"""
Automated backup from {shop_name}
Generated on: {current_time.strftime('%d/%m/%Y %H:%M:%S')} IST

This backup contains:
- Customer information
- Battery records and history
- Inventory items and transactions
- User accounts
- System settings

Please store this backup file safely.

This is an automated email from your Battery Repair ERP System.
                """.strip()
                
                # Send email
                success = self.send_email_with_attachment(
                    settings['recipient_email'],
                    subject,
                    body,
                    temp_file_path,
                    filename
                )
                
                # Clean up temporary file
                os.unlink(temp_file_path)
                
                if success:
                    # Log successful backup
                    SystemSettings.set_setting('last_backup_email_sent', current_time.isoformat())
                    db.session.commit()
                    logger.info("Automated backup completed successfully")
                else:
                    logger.error("Failed to send automated backup email")
                    
            except Exception as e:
                logger.error(f"Error creating automated backup: {str(e)}")
    
    def test_email_configuration(self, test_recipient=None):
        """Test email configuration by sending a test email"""
        settings = self.get_email_settings()
        
        if not all([settings['smtp_email'], settings['smtp_password']]):
            return False, "Email credentials not configured"
        
        recipient = test_recipient or settings['recipient_email']
        if not recipient:
            return False, "No recipient email specified"
        
        try:
            # Test SMTP connection
            server = smtplib.SMTP(self.smtp_server, self.smtp_port)
            server.starttls()
            server.login(settings['smtp_email'], settings['smtp_password'])
            
            # Send test email
            msg = MIMEMultipart()
            msg['From'] = settings['smtp_email']
            msg['To'] = recipient
            msg['Subject'] = "Test Email - Battery Repair ERP System"
            
            body = f"""
This is a test email from your Battery Repair ERP System.

Email configuration is working correctly!

Sent at: {get_indian_now().strftime('%d/%m/%Y %H:%M:%S')} IST
            """.strip()
            
            msg.attach(MIMEText(body, 'plain'))
            server.sendmail(settings['smtp_email'], recipient, msg.as_string())
            server.quit()
            
            return True, "Test email sent successfully"
            
        except Exception as e:
            return False, f"Email test failed: {str(e)}"

class BackupScheduler:
    def __init__(self):
        self.email_service = EmailService()
        self.scheduler_thread = None
        self.scheduler_running = False
    
    def setup_schedule(self):
        """Set up backup schedule based on system settings"""
        with app.app_context():
            settings = self.email_service.get_email_settings()
            
            if not settings['backup_enabled']:
                logger.info("Backup email disabled, no schedule set")
                return
            
            schedule.clear()  # Clear existing schedules
            
            backup_time = settings['backup_time']  # Format: "HH:MM"
            frequency = settings['backup_frequency']
            
            # Convert IST time to UTC for proper scheduling
            ist_hour, ist_minute = map(int, backup_time.split(':'))
            # IST is UTC+5:30, so subtract 5 hours 30 minutes to get UTC time
            utc_hour = ist_hour - 5
            utc_minute = ist_minute - 30
            
            # Handle minute underflow
            if utc_minute < 0:
                utc_minute += 60
                utc_hour -= 1
            
            # Handle hour underflow (previous day)
            if utc_hour < 0:
                utc_hour += 24
            
            utc_time = f"{utc_hour:02d}:{utc_minute:02d}"
            
            if frequency == 'daily':
                schedule.every().day.at(utc_time).do(self.email_service.create_and_send_backup)
            elif frequency == 'weekly':
                schedule.every().sunday.at(utc_time).do(self.email_service.create_and_send_backup)
            elif frequency == 'monthly':
                # Schedule for 1st of each month
                schedule.every().day.at(utc_time).do(self._monthly_backup_check)
            
            logger.info(f"Backup scheduled: {frequency} at {backup_time} IST (UTC: {utc_time})")
    
    def _monthly_backup_check(self):
        """Check if it's the first day of month for monthly backups"""
        current_time = get_indian_now()
        if current_time.day == 1:
            self.email_service.create_and_send_backup()
    
    def start_scheduler(self):
        """Start the backup scheduler in a separate thread"""
        if self.scheduler_running:
            return
        
        self.setup_schedule()
        self.scheduler_running = True
        
        def run_scheduler():
            logger.info("Backup scheduler thread started")
            while self.scheduler_running:
                try:
                    schedule.run_pending()
                    time.sleep(60)  # Check every minute
                except Exception as e:
                    logger.error(f"Error in backup scheduler: {e}")
                    time.sleep(60)  # Wait longer if there's an error
            logger.info("Backup scheduler thread stopped")
        
        self.scheduler_thread = threading.Thread(target=run_scheduler, daemon=True)
        self.scheduler_thread.start()
        logger.info("Backup scheduler started")
    
    def stop_scheduler(self):
        """Stop the backup scheduler"""
        self.scheduler_running = False
        schedule.clear()
        logger.info("Backup scheduler stopped")
    
    def restart_scheduler(self):
        """Restart the backup scheduler with new settings"""
        self.stop_scheduler()
        time.sleep(1)  # Brief pause
        self.start_scheduler()

# Global scheduler instance
backup_scheduler = BackupScheduler()