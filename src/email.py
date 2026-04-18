import os
import resend
from abc import ABC, abstractmethod
from typing import Optional

class EmailBackend(ABC):
    @abstractmethod
    def send_email(self, to: str, subject: str, html_content: str):
        pass

class ConsoleEmailBackend(EmailBackend):
    """Fallback backend that prints to console for local dev or when API key is missing."""
    def send_email(self, to: str, subject: str, html_content: str):
        print("\n" + "="*50)
        print("DEBUG: EMAIL SENT (CONSOLE BACKEND)")
        print(f"To: {to}")
        print(f"Subject: {subject}")
        print(f"Content: {html_content}")
        print("="*50 + "\n")

class ResendEmailBackend(EmailBackend):
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("RESEND_API_KEY")
        if self.api_key:
            resend.api_key = self.api_key

    def send_email(self, to: str, subject: str, html_content: str):
        if not self.api_key:
            return ConsoleEmailBackend().send_email(to, subject, html_content)
        
        try:
            # Resend default trial sender
            # In production, change to a verified domain email
            from_email = os.getenv("EMAIL_FROM", "onboarding@resend.dev")
            resend.Emails.send({
                "from": f"Argus <{from_email}>",
                "to": to,
                "subject": subject,
                "html": html_content
            })
        except Exception as e:
            # Log error and fallback to console for visibility in logs
            print(f"ERROR: Failed to send email via Resend: {e}")
            ConsoleEmailBackend().send_email(to, subject, html_content)

def get_email_backend() -> EmailBackend:
    """Factory to get the configured email backend."""
    api_key = os.getenv("RESEND_API_KEY")
    if api_key and api_key != "your_resend_api_key_here":
        return ResendEmailBackend(api_key)
    return ConsoleEmailBackend()

def send_verification_email(to_email: str, token: str):
    """Helper to send the verification email."""
    backend = get_email_backend()
    base_url = os.getenv("BASE_URL", "http://localhost:8000")
    verify_url = f"{base_url}/auth/verify-email?token={token}"
    
    subject = "Please verify your email - Argus"
    html = f"""
    <div style="font-family: sans-serif; max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #eee; border-radius: 8px;">
        <h1 style="color: #333 text-align: center;">Welcome to Argus!</h1>
        <p>Thank you for registering. Please click the button below to verify your email address and activate your account:</p>
        <div style="text-align: center; margin: 30px 0;">
            <a href="{verify_url}" style="background-color: #007bff; color: white; padding: 12px 24px; text-decoration: none; border-radius: 5px; font-weight: bold;">Verify Email Address</a>
        </div>
        <p style="color: #666; font-size: 14px;">If the button above doesn't work, copy and paste this URL into your browser:</p>
        <p style="word-break: break-all; color: #007bff; font-size: 12px;">{verify_url}</p>
        <hr style="border: 0; border-top: 1px solid #eee; margin: 20px 0;">
        <p style="color: #999; font-size: 12px; text-align: center;">This link will expire in 24 hours. If you did not create an account, please ignore this email.</p>
    </div>
    """
    backend.send_email(to_email, subject, html)

def send_password_reset_email(to_email: str, token: str):
    """Helper to send the password reset email."""
    backend = get_email_backend()
    base_url = os.getenv("BASE_URL", "http://localhost:8000")
    reset_url = f"{base_url}/auth/reset-password?token={token}"
    
    subject = "Password Reset Request - Argus"
    html = f"""
    <div style="font-family: sans-serif; max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #eee; border-radius: 8px;">
        <h1 style="color: #333; text-align: center;">Password Reset</h1>
        <p>We received a request to reset the password for your Argus account. Click the button below to proceed:</p>
        <div style="text-align: center; margin: 30px 0;">
            <a href="{reset_url}" style="background-color: #dc3545; color: white; padding: 12px 24px; text-decoration: none; border-radius: 5px; font-weight: bold;">Reset Password</a>
        </div>
        <p style="color: #666; font-size: 14px;">This link will expire in 1 hour.</p>
        <p style="color: #666; font-size: 14px;">If you did not request a password reset, you can safely ignore this email.</p>
        <hr style="border: 0; border-top: 1px solid #eee; margin: 20px 0;">
        <p style="color: #999; font-size: 12px; text-align: center;">Argus System Notification</p>
    </div>
    """
    backend.send_email(to_email, subject, html)
