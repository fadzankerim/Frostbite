"""/api/me/ - podaci i radnje prijavljenog korisnika."""
from django.urls import path

from badges import api as badges_api
from clubs import api as clubs_api
from tours import api_hiker

from . import api

app_name = 'api_me'

urlpatterns = [
    path('profile/', api.ProfileView.as_view(), name='profile'),
    path('password/', api.PasswordChangeView.as_view(), name='password'),
    path('registrations/', api_hiker.MyRegistrationsView.as_view(), name='registrations'),
    path('registrations/<int:pk>/cancel/', api_hiker.CancelRegistrationView.as_view(), name='cancel'),
    path('memberships/', clubs_api.MyMembershipsView.as_view(), name='memberships'),
    path('guide-invitations/', clubs_api.MyGuideInvitationsView.as_view(), name='guide_invitations'),
    path('guide-invitations/<int:pk>/accept/', clubs_api.GuideInvitationAnswerView.as_view(),
         {'answer': 'accept'}, name='guide_invitation_accept'),
    path('guide-invitations/<int:pk>/decline/', clubs_api.GuideInvitationAnswerView.as_view(),
         {'answer': 'decline'}, name='guide_invitation_decline'),
    path('badges/', badges_api.MyBadgesView.as_view(), name='badges'),
    path('badges/seen/', badges_api.MyBadgesSeenView.as_view(), name='badges_seen'),
]
