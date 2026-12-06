"""BoneToPix: 3D animation -> pixel-art sprite pipeline (Blender -> Unity).

Core modules here are pure Python + numpy so they run both in a normal
Python interpreter and inside Blender's bundled Python. Everything that needs
``bpy`` lives in :mod:`bonetopix.blender`.
"""

__version__ = "0.1.0"
