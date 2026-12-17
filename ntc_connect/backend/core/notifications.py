from .models import GroupModerator, Membership, Notification


def notify_user(recipient, message, target_url="", actor=None):
    if actor and recipient.pk == actor.pk:
        return None
    return Notification.objects.create(
        recipient=recipient,
        actor=actor,
        message=message,
        target_url=target_url,
    )


def notify_group_managers(group, message, target_url="", actor=None):
    recipient_ids = {group.creator_id}
    recipient_ids.update(GroupModerator.objects.filter(group=group).values_list("user_id", flat=True))
    if actor:
        recipient_ids.discard(actor.pk)
    Notification.objects.bulk_create(
        [
            Notification(recipient_id=user_id, actor=actor, message=message, target_url=target_url)
            for user_id in recipient_ids
        ]
    )


def notify_group_members(group, message, target_url="", actor=None):
    recipient_ids = set(
        Membership.objects.filter(group=group, status=Membership.STATUS_APPROVED).values_list("user_id", flat=True)
    )
    if actor:
        recipient_ids.discard(actor.pk)
    Notification.objects.bulk_create(
        [
            Notification(recipient_id=user_id, actor=actor, message=message, target_url=target_url)
            for user_id in recipient_ids
        ]
    )
