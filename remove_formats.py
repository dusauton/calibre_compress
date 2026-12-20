"""Dialog: delete one format from books that also have another format
(e.g. remove EPUB from manga that also exist as CBZ)."""

try:
    from qt.core import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                         QRadioButton, QVBoxLayout, QButtonGroup)
except ImportError:
    from PyQt5.Qt import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                          QRadioButton, QVBoxLayout, QButtonGroup)

from calibre_plugins.comic_compressor.config import prefs

prefs.defaults['remove_fmt'] = 'EPUB'
prefs.defaults['keep_fmt'] = 'CBZ'

ANY_COMIC = 'Any comic format (CBZ, CBR, CB7)'
COMIC_FORMATS = {'CBZ', 'CBR', 'CB7'}


class RemoveFormatDialog(QDialog):

    def __init__(self, gui, db, selected_ids):
        QDialog.__init__(self, gui)
        self.db = db
        self.selected_ids = list(selected_ids)
        self.all_ids = None
        self.setWindowTitle('Delete a duplicate format')
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)

        intro = QLabel('Delete one format from books that also have another format, '
                       'for example the EPUB from manga that also exist as CBZ. '
                       'Books that only have the format to delete are never touched.')
        intro.setWordWrap(True)
        lay.addWidget(intro)

        form = QFormLayout()
        fmts = sorted(set(db.all_field_names('formats')) if hasattr(db, 'all_field_names') else
                      {'EPUB', 'CBZ', 'CBR', 'CB7', 'PDF', 'MOBI', 'AZW3'})
        self.remove_box = QComboBox()
        self.remove_box.addItems(fmts)
        self._select(self.remove_box, prefs['remove_fmt'])
        form.addRow('Delete this format:', self.remove_box)

        self.keep_box = QComboBox()
        self.keep_box.addItem(ANY_COMIC)
        self.keep_box.addItems(fmts)
        self._select(self.keep_box, prefs['keep_fmt'])
        form.addRow('...only if the book also has:', self.keep_box)
        lay.addLayout(form)

        self.r_sel = QRadioButton('Selected books (%d)' % len(self.selected_ids))
        self.r_all = QRadioButton('Whole library')
        grp = QButtonGroup(self)
        grp.addButton(self.r_sel)
        grp.addButton(self.r_all)
        (self.r_sel if self.selected_ids else self.r_all).setChecked(True)
        self.r_sel.setEnabled(bool(self.selected_ids))
        lay.addWidget(self.r_sel)
        lay.addWidget(self.r_all)

        self.preview = QLabel()
        self.preview.setWordWrap(True)
        lay.addWidget(self.preview)

        note = QLabel('<i>Deleted files go to calibre\'s trash and can be restored for a while '
                      '(Remove books button &rarr; Restore recently deleted).</i>')
        note.setWordWrap(True)
        lay.addWidget(note)

        self.bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)
        lay.addWidget(self.bb)

        for w in (self.remove_box, self.keep_box):
            w.currentIndexChanged.connect(self.update_preview)
        self.r_sel.toggled.connect(self.update_preview)
        self.update_preview()

    @staticmethod
    def _select(box, text):
        i = box.findText(text)
        if i >= 0:
            box.setCurrentIndex(i)

    def candidate_ids(self):
        if self.r_all.isChecked():
            if self.all_ids is None:
                self.all_ids = list(self.db.all_book_ids())
            return self.all_ids
        return self.selected_ids

    def matches(self):
        remove = self.remove_box.currentText().upper()
        keep = self.keep_box.currentText()
        keep_set = COMIC_FORMATS if keep == ANY_COMIC else {keep.upper()}
        keep_set = keep_set - {remove}
        out = []
        if not keep_set:
            return out
        for book_id in self.candidate_ids():
            fmts = {f.upper() for f in (self.db.formats(book_id, verify_formats=False) or ())}
            if remove in fmts and fmts & keep_set:
                out.append(book_id)
        return out

    def update_preview(self):
        remove = self.remove_box.currentText()
        keep = self.keep_box.currentText()
        ok = self.bb.button(QDialogButtonBox.StandardButton.Ok)
        if keep.upper() == remove.upper():
            self.preview.setText('<b style="color:red">Choose two different formats.</b>')
            ok.setEnabled(False)
            return
        ids = self.matches()
        self.found = ids
        titles = [self.db.field_for('title', i) for i in ids[:5]]
        more = ' ...' if len(ids) > 5 else ''
        self.preview.setText('<p><b>%d</b> book(s) will lose their %s file.</p>%s' % (
            len(ids), remove, ('<p>' + '; '.join(titles) + more + '</p>') if ids else ''))
        ok.setText('Delete %s from %d book(s)' % (remove, len(ids)))
        ok.setEnabled(bool(ids))

    def accept(self):
        prefs['remove_fmt'] = self.remove_box.currentText()
        prefs['keep_fmt'] = self.keep_box.currentText()
        QDialog.accept(self)
