from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError

from accounts.phone import normalize_phone

from .models import Employee


class EmployeeCreationForm(forms.ModelForm):
    """Bitta formadan xodim qo'shish: login (telefon) + parol + ism va filial/smena birga.

    Saqlanganda `User` (rol — xodim) va unga bog'langan `Employee` yaratiladi.
    Admin `changeform_view` tranzaksiya ichida ishlaydi — biror xato bo'lsa, foydalanuvchi ham yaratilmaydi.
    """

    phone = forms.CharField(
        label="Telefon raqami",
        help_text="Xodim shu raqam bilan kiradi. Masalan: +998 90 123 45 67 yoki 901234567",
    )
    first_name = forms.CharField(label="Ism", max_length=150)
    last_name = forms.CharField(label="Familiya", max_length=150)
    password1 = forms.CharField(
        label="Parol",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text=password_validation.password_validators_help_text_html(),
    )
    password2 = forms.CharField(
        label="Parolni tasdiqlang",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = Employee
        fields = ("branch", "shift", "position", "employee_type", "can_enroll")

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data["phone"])
        if phone is None:
            raise ValidationError("Telefon raqami noto'g'ri. Masalan: +998 90 123 45 67")
        if get_user_model().objects.filter(username=phone).exists():
            raise ValidationError("Bu telefon raqami bilan foydalanuvchi allaqachon mavjud.")
        return phone

    def clean(self):
        cleaned = super().clean()
        password1, password2 = cleaned.get("password1"), cleaned.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "Parollar bir xil emas.")
        elif password1:
            candidate = get_user_model()(
                username=cleaned.get("phone") or "",
                first_name=cleaned.get("first_name") or "",
                last_name=cleaned.get("last_name") or "",
            )
            try:
                password_validation.validate_password(password1, candidate)
            except ValidationError as error:
                self.add_error("password1", error)
        return cleaned

    def save(self, commit=True):
        user = get_user_model().objects.create_user(
            username=self.cleaned_data["phone"],
            password=self.cleaned_data["password1"],
            first_name=self.cleaned_data["first_name"],
            last_name=self.cleaned_data["last_name"],
            role="employee",
        )
        employee = super().save(commit=False)
        employee.user = user
        if commit:
            employee.save()
        return employee
