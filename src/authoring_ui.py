"""Shared model choice and input review for the desktop graph editors."""

from .desktop import icon
from .workspace_ui import workspace_dialog


def model_control():
    spark = icon("M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5z")
    return (f'<div class="author-model"><button type="button" class="ld-button" data-author-choose '
            f'aria-haspopup="dialog" aria-controls="author-model-dialog">{spark}<span>Authoring model</span>'
            '<strong data-author-name></strong><span aria-hidden="true">⌄</span></button></div>')


def authoring_dialogs():
    cancel = '<button type="button" class="ld-button" data-dialog-close>Cancel</button>'
    chooser = workspace_dialog("author-model-dialog", "Authoring model",
                               '<div class="author-model-list"></div><p data-author-error role="alert" hidden></p>',
                               '<button type="button" class="ld-button" data-dialog-close>Close</button>')
    review = workspace_dialog("author-input-dialog", "Review model input",
                              '<p data-author-recipient></p><p data-author-instance hidden></p><div data-author-messages></div>'
                              '<p data-author-progress role="status"></p>',
                              cancel + '<button type="button" class="ld-button primary" data-author-send disabled>Send to model</button>')
    return chooser + review
