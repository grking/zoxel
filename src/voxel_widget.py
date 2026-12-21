# voxel_widget.py
# A 3D OpenGL QT Widget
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

import math
import array
import ctypes
import sys
from PySide6 import QtCore, QtGui, QtOpenGL, QtOpenGLWidgets
from OpenGL.GL import *
import numpy
import voxel
from euclid import LineSegment3, Plane, Point3, Vector3
from tool import EventData, MouseButtons, KeyModifiers
from voxel_grid import GridPlanes
from voxel_grid import VoxelGrid
import time

class GLWidget(QtOpenGLWidgets.QOpenGLWidget):

    # Constants for referring to axis
    X_AXIS = 1
    Y_AXIS = 2
    Z_AXIS = 3
    
    # Drag types
    DRAG_START = 1
    DRAG_END = 2
    DRAG = 3

    @property
    def axis_grids(self):
        return self._display_axis_grids
    @axis_grids.setter
    def axis_grids(self, value):
        self._display_axis_grids = value
        self.update()

    @property
    def wireframe(self):
        return self._display_wireframe
    @wireframe.setter
    def wireframe(self, value):
        self._display_wireframe = value
        self.update()

    @property
    def voxel_colour(self):
        return self._voxel_colour
    @voxel_colour.setter
    def voxel_colour(self, value):
        self._voxel_colour = value

    @property
    def background(self):
        return self._background_colour
    @background.setter
    def background(self, value):
        self._background_colour = value
        self.update()

    @property
    def voxel_edges(self):
        return self._voxeledges
    @voxel_edges.setter
    def voxel_edges(self, value):
        self._voxeledges = value
        self.update()

    @property
    def grids(self):
        return self._grids

    # Our signals
    mouse_click_event = QtCore.Signal()
    start_drag_event = QtCore.Signal()
    drag_event = QtCore.Signal()
    end_drag_event = QtCore.Signal()

    def __init__(self, parent = None):
        QtOpenGLWidgets.QOpenGLWidget.__init__(self, parent)
        # Viewport size (device-independent pixels)
        self._width = 1
        self._height = 1
        # Default values
        self._background_colour = QtGui.QColor("silver")
        self._display_wireframe = False
        self._voxel_colour = QtGui.QColor.fromHsvF(0, 1.0, 1.0)
        self._voxeledges = True
        # Mouse position
        self._mouse = QtCore.QPoint()
        self._mouse_absolute = QtCore.QPoint()
        self.mouse_delta_relative = (0,0)
        self.mouse_delta_absolute = (0,0)
        self.mouse_position = (0,0)
        # Default camera
        self.reset_camera(False)
        # zoom
        self._zoom_speed = 0.1
        # Render axis grids?
        self._display_axis_grids = True
        # Our voxel scene
        self.voxels = voxel.VoxelData()
        # Grid manager
        self._grids = VoxelGrid(self.voxels)
        # create the default _grids
        self.grids.add_grid_plane(GridPlanes.X, offset = 0, visible = True,
            color = QtGui.QColor(0x6c, 0x7d, 0x67))
        self.grids.add_grid_plane(GridPlanes.Y, offset = 0, visible = True,
            color = QtGui.QColor(0x65, 0x65, 0x7b))
        self.grids.add_grid_plane(GridPlanes.Z, offset = self.voxels.depth,
            visible = True, color = QtGui.QColor(0x7b, 0x65, 0x68))
        # Used to track the z component of various mouse activity
        self._depth_focus = 1
        # Keep track how long mouse buttons are down for
        self._mousedown_time = 0
        self._button_down = None
        self._dragging = False
        self._key_modifiers = 0
        self._texture_obj = None
        # Destroy GL resources while the context is still available
        app = QtCore.QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._cleanup_gl)

    # Called on application quit, before the GL context is destroyed
    def _cleanup_gl(self):
        if self._texture_obj is not None and self.context() is not None:
            self._bind_gl()
            self._texture_obj.destroy()
            self._texture_obj = None

    # Reset the control and clear all data
    def clear(self):
        self.voxels.clear()
        self.refresh()

    # Force an update of our internal data
    def refresh(self):
        self.build_mesh()
        self.build_grids()
        self.update()

    # Reset camera position to defaults
    def reset_camera(self, update = True):
        self._translate_x = 0
        self._translate_y = 0
        self._translate_z = -30
        self._rotate_x = 0
        self._rotate_y = 0
        self._rotate_z = 0
        if update:
            self.update()

    # Initialise OpenGL
    def initializeGL(self):
        # Test we have a valid context
        version = glGetString(GL_VERSION)
        if not version:
            raise Exception("Failed to create an OpenGL context.")
        # Set background colour
        self._clear_colour(self._background_colour)
        # Our polygon winding order is clockwise
        glFrontFace(GL_CW)
        # Enable depth testing
        glEnable(GL_DEPTH_TEST)
        # Enable backface culling
        glCullFace(GL_BACK)
        glEnable(GL_CULL_FACE)
        # Shade model
        glShadeModel(GL_SMOOTH)
        # Texture support
        glEnable(GL_TEXTURE_2D)
        # Load our texture
        image = QtGui.QImage(":/images/gfx/texture.png")
        self._texture_obj = QtOpenGL.QOpenGLTexture(image)
        self._texture_obj.setMinificationFilter(
            QtOpenGL.QOpenGLTexture.Filter.LinearMipMapLinear)
        self._texture_obj.setMagnificationFilter(
            QtOpenGL.QOpenGLTexture.Filter.Linear)
        self._texture_obj.setWrapMode(
            QtOpenGL.QOpenGLTexture.WrapMode.Repeat)
        self._texture = self._texture_obj.textureId()
        self.build_mesh()
        # Setup our lighting
        self.setup_lights()

    # Set the GL clear colour from a QColor
    def _clear_colour(self, colour):
        glClearColor(colour.redF(), colour.greenF(), colour.blueF(),
            colour.alphaF())

    # Render our scene
    def paintGL(self):
        self._clear_colour(self._background_colour)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glLoadIdentity()
        glTranslatef(self._translate_x, self._translate_y, self._translate_z)
        glRotated(self._rotate_x, 1.0, 0.0, 0.0)
        glRotated(self._rotate_y, 0.0, 1.0, 0.0)
        glRotated(self._rotate_z, 0.0, 0.0, 1.0)

        # Enable vertex buffers
        glEnableClientState(GL_VERTEX_ARRAY)
        glEnableClientState(GL_TEXTURE_COORD_ARRAY)
        glEnableClientState(GL_COLOR_ARRAY)
        glEnableClientState(GL_NORMAL_ARRAY)

        # Wireframe?
        if self.wireframe:
            glPolygonMode(GL_FRONT, GL_LINE)

        # Bind our texture
        glBindTexture(GL_TEXTURE_2D, self._texture)

        # Describe our buffers
        glVertexPointer(3, GL_FLOAT, 0, self._vertices)
        if self._voxeledges:
            glTexCoordPointer(2, GL_FLOAT, 0, self._uvs)
        else:
            glDisable(GL_TEXTURE_2D)
        glColorPointer(3, GL_UNSIGNED_BYTE, 0, self._colours)
        glNormalPointer(GL_FLOAT, 0, self._normals)

        # Render the buffers
        glDrawArrays(GL_TRIANGLES, 0, self._num_vertices)

        glDisableClientState(GL_VERTEX_ARRAY)
        glDisableClientState(GL_TEXTURE_COORD_ARRAY)
        glDisableClientState(GL_COLOR_ARRAY)
        glDisableClientState(GL_NORMAL_ARRAY)

        if not self._voxeledges:
            glEnable(GL_TEXTURE_2D)

        # draw the grids
        if self._display_axis_grids:
            self.grids.paint()

        # Default back to filled rendering
        glPolygonMode(GL_FRONT, GL_FILL)

    # Window is resizing
    def resizeGL(self, width, height):
        # Store the logical size; GL operates on device pixels
        self._width = self.width()
        self._height = self.height()
        dpr = self.devicePixelRatioF()
        pixel_w = max(1, int(self._width * dpr))
        pixel_h = max(1, int(self._height * dpr))
        glViewport(0, 0, pixel_w, pixel_h)
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        self.perspective(45.0, float(pixel_w) / pixel_h, 0.1, 300)
        glMatrixMode(GL_MODELVIEW)

    # Render scene as colour ID's
    def paintID(self):
        # Disable lighting
        glDisable(GL_LIGHTING)
        glDisable(GL_TEXTURE_2D)

        # Render with white background
        self._clear_colour(QtGui.QColor.fromRgb(0xff, 0xff, 0xff))

        # Ensure we fill our polygons
        glPolygonMode(GL_FRONT, GL_FILL)

        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glLoadIdentity()
        glTranslatef(self._translate_x, self._translate_y, self._translate_z)
        glRotated(self._rotate_x, 1.0, 0.0, 0.0)
        glRotated(self._rotate_y, 0.0, 1.0, 0.0)
        glRotated(self._rotate_z, 0.0, 0.0, 1.0)

        # Enable vertex buffers
        glEnableClientState(GL_VERTEX_ARRAY)
        glEnableClientState(GL_COLOR_ARRAY)
        glEnableClientState(GL_NORMAL_ARRAY)

        # Describe our buffers
        glVertexPointer(3, GL_FLOAT, 0, self._vertices)
        glColorPointer(3, GL_UNSIGNED_BYTE, 0, self._colour_ids)
        glNormalPointer(GL_FLOAT, 0, self._normals)

        # Render the buffers
        glDrawArrays(GL_TRIANGLES, 0, self._num_vertices)

        glDisableClientState(GL_VERTEX_ARRAY)
        glDisableClientState(GL_COLOR_ARRAY)
        glDisableClientState(GL_NORMAL_ARRAY)

        # Set background colour back to original
        self._clear_colour(self._background_colour)

        # Re-enable lighting
        glEnable(GL_LIGHTING)
        glEnable(GL_TEXTURE_2D)

    def perspective(self, fovY, aspect, zNear, zFar):
        fH = math.tan(fovY / 360.0 * math.pi) * zNear
        fW = fH * aspect
        glFrustum(-fW, fW, -fH, fH, zNear, zFar)

    def setup_lights(self):
        glEnable(GL_LIGHTING)
        glEnable(GL_LIGHT0)
        glEnable(GL_COLOR_MATERIAL)

    # Build a mesh from our current voxel data
    def build_mesh(self):
        # Grab the voxel vertices
        (self._vertices, self._colours, self._normals,
         self._colour_ids, self._uvs) = self.voxels.get_vertices()
        self._num_vertices = len(self._vertices) // 3
        self._vertices = array.array("f", self._vertices).tobytes()
        self._colours = array.array("B", self._colours).tobytes()
        self._colour_ids = array.array("B", self._colour_ids).tobytes()
        self._normals = array.array("f", self._normals).tobytes()
        self._uvs = array.array("f", self._uvs).tobytes()

    # Build axis grids
    def build_grids(self):
        self.grids.update_grid_plane(self.voxels)

    def mousePressEvent(self, event):

        self._key_modifiers = event.modifiers()
        self._mousedown_time = time.time()

        pos = event.position().toPoint()
        self._mouse = pos
        self._mouse_absolute = pos
        self.mouse_position = (self._mouse.x(),self._mouse.y())

        self._button_down = None
        if event.buttons() & QtCore.Qt.MouseButton.LeftButton:
            self._button_down = MouseButtons.LEFT
        elif event.buttons() & QtCore.Qt.MouseButton.MiddleButton:
            self._button_down = MouseButtons.MIDDLE
        elif event.buttons() & QtCore.Qt.MouseButton.RightButton:
            self._button_down = MouseButtons.RIGHT

        self.makeCurrent()
        # Remember the 3d coordinates of this click
        mx, my, mz, d = self.window_to_world(pos.x(), pos.y())
        mxd, myd, mzd, _ = self.window_to_world(pos.x() + 1, pos.y(), d)
        self._htranslate = ((mxd - mx), (myd - my), (mzd - mz))
        mxd, myd, mzd, _ = self.window_to_world(pos.x(), pos.y() + 1, d)
        self._vtranslate = ((mxd - mx), (myd - my), (mzd - mz))
        # Work out translation for x,y
        ax, ay = self.view_axis()
        if ax == self.X_AXIS:
            self._htranslate = abs(self._htranslate[0])
        if ax == self.Y_AXIS:
            self._htranslate = abs(self._htranslate[1])
        if ax == self.Z_AXIS:
            self._htranslate = abs(self._htranslate[2])
        if ay == self.X_AXIS:
            self._vtranslate = abs(self._vtranslate[0])
        if ay == self.Y_AXIS:
            self._vtranslate = abs(self._vtranslate[1])
        if ay == self.Z_AXIS:
            self._vtranslate = abs(self._vtranslate[2])
        self._depth_focus = d

    def mouseMoveEvent(self, event):

        pos = event.position().toPoint()
        self.mouse_position = (pos.x(), pos.y())

        ctrl = bool(self._key_modifiers
                    & QtCore.Qt.KeyboardModifier.ControlModifier)
        shift = bool(self._key_modifiers
                     & QtCore.Qt.KeyboardModifier.ShiftModifier)

        # Screen units delta
        dx = pos.x() - self._mouse.x()
        dy = pos.y() - self._mouse.y()
        
        # Remember the mouse deltas
        self.mouse_delta_relative = (dx, dy)
        self.mouse_delta_absolute = (pos.x() - self._mouse_absolute.x(),
            pos.y() - self._mouse_absolute.y())

        # Maybe we are dragging
        if time.time() - self._mousedown_time > 0.3 and not self._dragging:
            self._dragging = True
            # Announce the start of a drag
            x, y, z, face = self.window_to_voxel(pos.x(), pos.y())
            self.send_drag(self.DRAG_START, x, y, z, pos.x(), pos.y(), face)
            self.refresh()
        elif time.time() - self._mousedown_time > 0.3 and self._dragging:
            # Already dragging - send a drag event
            x, y, z, face = self.window_to_voxel(pos.x(), pos.y())
            self.send_drag(self.DRAG, x, y, z, pos.x(), pos.y(), face)
            self.refresh()
                        
        # Right mouse button held down with CTRL key - rotate
        # Or middle mouse button held 
        if ((event.buttons() & QtCore.Qt.MouseButton.RightButton and ctrl)
            or ((event.buttons() & QtCore.Qt.MouseButton.MiddleButton)
                and not ctrl)):
            self._rotate_x = self._rotate_x + dy
            self._rotate_y = self._rotate_y + dx
            self.update()

        # Middle mouse button held down with CTRL - translate
        if event.buttons() & QtCore.Qt.MouseButton.MiddleButton and ctrl:
            
            # Work out the translation in 3d space
            self._translate_x = self._translate_x + dx * self._htranslate
            self._translate_y = self._translate_y + ((-dy) * self._vtranslate)
            self.refresh()

        self._mouse = pos

    def mouseReleaseEvent(self, event):
        pos = event.position().toPoint()
        self._mouse = pos
        x, y, z, face = self.window_to_voxel(pos.x(), pos.y())
        # Send event depenand if this is a click or a drag
        if self._dragging:
            self._dragging = False
            self.send_drag(self.DRAG_END, x, y, z, pos.x(), pos.y(), face)
        else:
            self.send_mouse_click(x, y, z, pos.x(), pos.y(), face)
        self.refresh()

    def zoom_in(self):
        self._translate_z *= 1 - self._zoom_speed
        self.update()
        
    def zoom_out(self):
        self._translate_z *= 1 + self._zoom_speed        
        self.update()

    def wheelEvent(self, event):
        if event.angleDelta().y() > 0:
            self._translate_z *= 1 + self._zoom_speed
        else:
            self._translate_z *= 1 - self._zoom_speed
        self.update()

    # Make the GL context current and bind this widget's framebuffer.
    # Required before any GL calls made outside paintGL/initializeGL.
    def _bind_gl(self):
        self.makeCurrent()
        glBindFramebuffer(GL_FRAMEBUFFER, self.defaultFramebufferObject())

    # Convert device-independent widget coordinates (top-left origin) to
    # device pixels in GL coordinates (bottom-left origin), HiDPI aware.
    def _to_device(self, x, y):
        dpr = self.devicePixelRatioF()
        return x * dpr, (self._height - y) * dpr

    # The combined projection*modelview matrix and the current viewport
    def _mvp(self):
        model = numpy.array(glGetDoublev(GL_MODELVIEW_MATRIX),
            dtype=numpy.float64).reshape(4, 4).T
        proj = numpy.array(glGetDoublev(GL_PROJECTION_MATRIX),
            dtype=numpy.float64).reshape(4, 4).T
        viewport = glGetIntegerv(GL_VIEWPORT)
        return proj @ model, viewport

    # Unproject device pixel coordinates (bottom-left origin) and depth z
    # (0..1) into world space. Equivalent of gluUnProject.
    def _unproject(self, x, y, z):
        mvp, viewport = self._mvp()
        nx = (x - viewport[0]) * 2.0 / viewport[2] - 1.0
        ny = (y - viewport[1]) * 2.0 / viewport[3] - 1.0
        nz = 2.0 * z - 1.0
        world = numpy.linalg.inv(mvp) @ numpy.array([nx, ny, nz, 1.0])
        if world[3] == 0.0:
            return 0.0, 0.0, 0.0
        world /= world[3]
        return world[0], world[1], world[2]

    # Project world space coordinates to device pixels. Equivalent of
    # gluProject.
    def _project(self, x, y, z):
        mvp, viewport = self._mvp()
        clip = mvp @ numpy.array([x, y, z, 1.0])
        if clip[3] == 0.0:
            return 0.0, 0.0, 0.0
        ndc = clip / clip[3]
        wx = viewport[0] + (ndc[0] + 1.0) * viewport[2] / 2.0
        wy = viewport[1] + (ndc[1] + 1.0) * viewport[3] / 2.0
        wz = (ndc[2] + 1.0) / 2.0
        return wx, wy, wz

    # Return voxel space x,y,z coordinates given x, y window coordinates
    # Also return an identifier which indicates which face was clicked on.
    # If the background was clicked on rather than a voxel, calculate and return
    # the location on the floor grid.
    def window_to_voxel(self, x, y):
        # Coordinates outside the widget have no voxel target; reading
        # pixels out of range would produce garbage IDs.
        if (x < 0 or y < 0 or x >= self.width() or y >= self.height()):
            return None, None, None, None
        self._bind_gl()
        # Convert to device pixels and invert the y axis
        dx, dy = self._to_device(x, y)
        # Render our scene using colour IDs
        self.paintID()
        # Grab the colour / ID at the coordinates
        pixel = (ctypes.c_ubyte * 3)()
        glReadPixels(int(dx), int(dy), 1, 1, GL_RGB, GL_UNSIGNED_BYTE, pixel)
        voxelid = pixel[0] << 16 | pixel[1] << 8 | pixel[2]

        # Perhaps we clicked on the background?
        if voxelid == 0xffffff:
            x, y, z = self.plane_intersection(dx, dy)
            if x is None:
                return None, None, None, None
            return x, y, z, None
        # Decode the colour ID into x,y,z,face
        x = (voxelid & 0xfe0000) >> 17
        y = (voxelid & 0x1fc00) >> 10
        z = (voxelid & 0x3f8) >> 3
        face = voxelid & 0x07
        # Return what we learned
        return x, y, z, face

    # Calculate the intersection between device pixel coordinates and a plane
    def plane_intersection(self, x, y):
        # Unproject coordinates into object space
        nx, ny, nz = self._unproject(x, y, 0.0)
        fx, fy, fz = self._unproject(x, y, 1.0)
        # Calculate the ray
        near = Point3(nx, ny, nz)
        far = Point3(fx, fy, fz)
        ray = LineSegment3(near, far)
        # Define our planes
        # XXX origin assumes planes are at zero offsets, should really
        # XXX respect any grid plane offset here
        origin = self.voxels.voxel_to_world(0, 0, self.voxels.depth)
        planes = (
            Plane(Vector3(1, 0, 0), origin[0]),
            Plane(Vector3(0, 1, 0), origin[1]),
            Plane(Vector3(0, 0, 1), origin[2]+0.001))
        intersection = None, None, None
        distance = sys.maxsize
        for plane in planes:
            # Get intersection point
            intersect = plane.intersect(ray)
            if intersect:
                # Adjust to voxel space coordinates
                x, y, z = self.voxels.world_to_voxel(intersect.x,
                    intersect.y, intersect.z)
                x = int(x)
                y = int(y)
                z = int(z)
                # Ignore out of bounds insections
                if not self.voxels.is_valid_bounds(x, y, z):
                    continue
                length = near.distance(Point3(intersect.x, intersect.y, intersect.z))
                if length < distance:
                    intersection = int(x), int(y), int(z)
                    distance = length
        return intersection

    # Determine the axis which are perpendicular to our viewing ray, ish
    def view_axis(self):
        self._bind_gl()
        # Shoot a ray into the scene
        dx, dy = self._to_device(self.width() / 2.0, self.height() / 2.0)
        x1, y1, z1 = self._unproject(dx, dy, 0.0)
        x2, y2, z2 = self._unproject(dx, dy, 1.0)
        dx = abs(x2 - x1)
        dy = abs(y2 - y1)
        dz = abs(z2 - z1)
        # The largest deviation is the axis we're looking down
        if dz >= dx and dz >= dy:
            return (self.X_AXIS, self.Y_AXIS)
        elif dy >= dx and dy >= dz:
            return (self.X_AXIS, self.Z_AXIS)
        return (self.Z_AXIS, self.Y_AXIS)

    # Convert window x,y coordinates into x,y,z world coordinates, also return
    # the depth
    def window_to_world(self, x, y, z = None):
        self._bind_gl()
        # Convert to device pixels and invert the y axis
        dx, dy = self._to_device(x, y)
        if z is None:
            # Find depth
            depth = (ctypes.c_float * 1)()
            glReadPixels(int(dx), int(dy), 1, 1,
                GL_DEPTH_COMPONENT, GL_FLOAT, depth)
            z = depth[0]
        fx, fy, fz = self._unproject(dx, dy, z)
        return fx, fy, fz, z

    # Convert x,y,z world coorindates to x,y window coordinates
    def world_to_window(self, x, y, z):
        self._bind_gl()
        wx, wy, wz = self._project(x, y, z)
        # Back to device-independent coordinates, top-left origin
        dpr = self.devicePixelRatioF()
        return wx / dpr, self._height - wy / dpr

    def _build_event(self, x, y, z, mouse_x, mouse_y, face):
        data = EventData()
        data.world_x = x
        data.world_y = y
        data.world_z = z
        data.face = face
        data.mouse_x = mouse_x
        data.mouse_y = mouse_y
        data.mouse_button = self._button_down
        data.key_modifiers = self._key_modifiers
        data.voxels = self.voxels
        return data

    def send_mouse_click(self, x, y, z, mouse_x, mouse_y, face):
        self.target = self._build_event(x, y, z, mouse_x, mouse_y, face)
        self.mouse_click_event.emit()

    def send_drag(self, dragtype, x, y, z, mouse_x, mouse_y, face):
        self.target = self._build_event(x, y, z, mouse_x, mouse_y, face)
        if dragtype == self.DRAG_START:
            self.start_drag_event.emit()
        elif dragtype == self.DRAG_END:
            self.end_drag_event.emit()
        elif dragtype == self.DRAG:
            self.drag_event.emit()
