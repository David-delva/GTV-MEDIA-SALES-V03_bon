from django.urls import path

from . import trash_views

urlpatterns = [
    path("trash", trash_views.TrashListView.as_view(), name="trash"),
    path("trash/empty", trash_views.TrashEmptyView.as_view(), name="trash-empty"),
    path("trash/<uuid:item_id>", trash_views.TrashItemView.as_view(), name="trash-item"),
    path(
        "trash/<uuid:item_id>/restore", trash_views.TrashRestoreView.as_view(), name="trash-restore"
    ),
]
