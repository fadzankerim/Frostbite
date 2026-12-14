from django import forms

from .models import Club


class ClubRequestForm(forms.ModelForm):
    """F09 - zahtjev za registraciju društva. Status, admin i datum postavlja server."""

    class Meta:
        model = Club
        fields = ['name', 'city', 'description', 'email', 'phone']
        widgets = {'description': forms.Textarea(attrs={'rows': 4, 'maxlength': 2000})}

    def validate_unique(self):
        # Jedinstvenost naziva provjerava baza, a servis vraća generičku poruku.
        pass

    def validate_constraints(self):
        pass
