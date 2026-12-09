import smtplib
from email.message import EmailMessage

# Tạo email thử từ địa chỉ giáo sư đề xuất.
message = EmailMessage()
message["From"] = "Skaid <do.not.reply@skidmore.edu>"
message["To"] = "thanhtran@skidmore.edu"
message["Subject"] = "Skaid SMTP test"
message.set_content("This is a test message from Skaid on Pi 2.")

# Dùng IP để thử vì Pi 2 chưa phân giải được mail.skidmore.edu.
with smtplib.SMTP("141.222.1.134", 25, timeout=10) as smtp:
    smtp.send_message(message)

print("SMTP server accepted the message.")