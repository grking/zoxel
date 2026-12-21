# mainwindow.py
# Zoxel - A Voxel Editor
# Copyright (c) 2013, Graham R King
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.

import sys
from PySide6 import QtGui, QtWidgets
from mainwindow import MainWindow
import resources_rc

def main():
    # The renderer uses the fixed-function pipeline, so we need a
    # compatibility profile context. Must be set before the QApplication
    # (and therefore any GL context) is created.
    glformat = QtGui.QSurfaceFormat()
    glformat.setDepthBufferSize(24)
    glformat.setVersion(2, 1)
    glformat.setProfile(
        QtGui.QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
    QtGui.QSurfaceFormat.setDefaultFormat(glformat)

    # create application
    app = QtWidgets.QApplication(sys.argv)

    # create mainWindow
    mainwindow = MainWindow()
    mainwindow.show()

    # Remember our main window
    app.mainwindow = mainwindow

    # Load system plugins
    mainwindow.load_plugins()

    # run main loop
    sys.exit(app.exec())

# call main function
if __name__ == '__main__':
    main()
