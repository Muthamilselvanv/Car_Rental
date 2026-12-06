from django.contrib import admin
from django.conf import settings  # Import Django settings module
from .utils import send_sms
from django import forms
import logging
from .models import *


@admin.register(Car)
class CarAdmin(admin.ModelAdmin):
    list_display = ('car_name','price','Luggage','Seats')

# admin.site.register(Car)

@admin.register(message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ('fullname', 'email', 'tellme')

@admin.register(RegisterData)
class RegisterDataAdmin(admin.ModelAdmin):
    list_display = ('username', 'age', 'contact', 'email', 'address')

@admin.register(LoginData)
class LogindataAdmin(admin.ModelAdmin):
    list_display = ('username','password')


logger = logging.getLogger(__name__)

@admin.register(MyReserve)
class MyReserveAdmin(admin.ModelAdmin):
    list_display = ['Car', 'name', 'email', 'approved', 'declined']
    actions = ['approve_reservations', 'decline_reservations']

    def approve_reservations(self, request, queryset):
        for reservation in queryset:
            reservation.approve_reservation()
            # Send SMS notification to the user
            send_sms(reservation.phone_number, f'Your reservation for {reservation.Car}has been approved. Thank you for choosing us.')
        self.message_user(request, "Selected reservations have been approved and notifications sent.")

    approve_reservations.short_description = "Approve selected reservations"

    def decline_reservations(self, request, queryset):
        for reservation in queryset:
            reservation.decline_reservation()
            # Send SMS notification to the user
            send_sms(reservation.phone_number, f'We regret to inform you that your reservation for {reservation.Car} has been declined.')
        self.message_user(request, "Selected reservations have been declined and notifications sent.")

    decline_reservations.short_description = "Decline selected reservations"

    # admin.site.register(MyReserve,MyReserveAdmin)


# Register your models here.
