try:
    from qt.core import (QCheckBox, QComboBox, QFormLayout, QLabel, QSpinBox,
                         QVBoxLayout, QWidget, QGroupBox)
except ImportError:
    from PyQt5.Qt import (QCheckBox, QComboBox, QFormLayout, QLabel, QSpinBox,
                          QVBoxLayout, QWidget, QGroupBox)

from calibre.utils.config import JSONConfig

prefs = JSONConfig('plugins/comic_compressor')
prefs.defaults['output_format'] = 'jpeg'      # jpeg | webp | keep
prefs.defaults['quality'] = 80
prefs.defaults['max_width'] = 0               # 0 = no limit
prefs.defaults['max_height'] = 2400           # 0 = no limit
prefs.defaults['auto_grayscale'] = True
prefs.defaults['min_saving_percent'] = 5
prefs.defaults['remove_original_format'] = True
prefs.defaults['keep_backup'] = False
prefs.defaults['threads'] = 0                 # 0 = automatic


FORMATS = [
    ('jpeg', 'JPEG (best compatibility, recommended)'),
    ('webp', 'WebP (smaller, but Kobo and many e-readers cannot open it)'),
    ('keep', 'Keep each page in its current format (WebP pages become JPEG)'),
]


class ConfigWidget(QWidget):

    def __init__(self):
        QWidget.__init__(self)
        outer = QVBoxLayout(self)

        img = QGroupBox('Images')
        f = QFormLayout(img)
        self.fmt = QComboBox()
        for key, label in FORMATS:
            self.fmt.addItem(label, key)
        idx = [k for k, _ in FORMATS].index(prefs['output_format']) if prefs['output_format'] in dict(FORMATS) else 0
        self.fmt.setCurrentIndex(idx)
        f.addRow('Page format:', self.fmt)

        self.quality = QSpinBox()
        self.quality.setRange(10, 100)
        self.quality.setValue(prefs['quality'])
        self.quality.setToolTip('70-85 is a good range. Lower = smaller files, more artefacts.')
        f.addRow('Quality:', self.quality)

        self.max_h = QSpinBox()
        self.max_h.setRange(0, 20000)
        self.max_h.setSuffix(' px')
        self.max_h.setSpecialValueText('No limit')
        self.max_h.setValue(prefs['max_height'])
        self.max_h.setToolTip('Pages taller than this are scaled down. 2400 px is plenty for most tablets.')
        f.addRow('Max page height:', self.max_h)

        self.max_w = QSpinBox()
        self.max_w.setRange(0, 20000)
        self.max_w.setSuffix(' px')
        self.max_w.setSpecialValueText('No limit')
        self.max_w.setValue(prefs['max_width'])
        self.max_w.setToolTip('Leave at "No limit" so double-page spreads keep their full width.')
        f.addRow('Max page width:', self.max_w)

        self.gray = QCheckBox('Store black && white pages as grayscale (great for manga)')
        self.gray.setChecked(prefs['auto_grayscale'])
        f.addRow(self.gray)
        outer.addWidget(img)

        lib = QGroupBox('Library')
        g = QFormLayout(lib)
        self.min_saving = QSpinBox()
        self.min_saving.setRange(0, 90)
        self.min_saving.setSuffix(' %')
        self.min_saving.setValue(prefs['min_saving_percent'])
        self.min_saving.setToolTip('If the new file is not at least this much smaller, the book is left untouched.')
        g.addRow('Only replace if it saves at least:', self.min_saving)

        self.remove_orig = QCheckBox('Remove the CBR/CB7 format after creating the CBZ')
        self.remove_orig.setChecked(prefs['remove_original_format'])
        g.addRow(self.remove_orig)

        self.backup = QCheckBox('Keep the original file as ORIGINAL_CBZ / ORIGINAL_CBR (uses extra space)')
        self.backup.setChecked(prefs['keep_backup'])
        g.addRow(self.backup)

        self.threads = QSpinBox()
        self.threads.setRange(0, 64)
        self.threads.setSpecialValueText('Automatic')
        self.threads.setValue(prefs['threads'])
        g.addRow('Worker threads:', self.threads)
        outer.addWidget(lib)

        note = QLabel('Output is always CBZ, because RAR archives cannot be written. '
                      'ComicInfo.xml and other non-image files are copied unchanged.')
        note.setWordWrap(True)
        outer.addWidget(note)
        outer.addStretch(1)

    def save_settings(self):
        prefs['output_format'] = self.fmt.currentData()
        prefs['quality'] = self.quality.value()
        prefs['max_height'] = self.max_h.value()
        prefs['max_width'] = self.max_w.value()
        prefs['auto_grayscale'] = self.gray.isChecked()
        prefs['min_saving_percent'] = self.min_saving.value()
        prefs['remove_original_format'] = self.remove_orig.isChecked()
        prefs['keep_backup'] = self.backup.isChecked()
        prefs['threads'] = self.threads.value()
