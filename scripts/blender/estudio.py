"""Estudio 3D que corre DENTRO de Blender (lo lanza `app.services.render3d`; no se importa desde la app).

Carga una escena escrita para el video (un .py con una función `escena(e)`) y la renderiza con Cycles en CPU, que es el
motor que funciona sin tarjeta gráfica ni pantalla. `e` (Estudio) trae luces, cámara, colores de la marca y piezas
básicas; para lo demás, la escena puede usar `bpy` directamente. Ejemplo: scripts/blender/ejemplo_edificio.py
"""
import importlib.util
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

COLORES = {"amarillo": "#FFE500", "tinta": "#17151F", "crema": "#EFE9DD", "blanco": "#FFFFFF", "gris": "#8A8794",
           "rojo": "#E5484D", "verde": "#30A46C", "azul": "#3E63DD"}


def _lineal(codigo):
    codigo = COLORES.get(codigo, codigo).lstrip("#")
    canales = [int(codigo[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return (*[c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in canales], 1.0)


class Estudio:
    """Piezas para armar una escena. Las medidas son metros, `t` son segundos y la altura es el eje Z."""

    def __init__(self, segundos, fps):
        self.segundos, self.fps = segundos, fps
        self.scene = bpy.context.scene
        self._materiales = {}

    def _cuadro(self, t):
        return 1 + t * self.fps

    def material(self, color, brillo=0.0):
        """Material de un color (nombre de COLORES o «#RRGGBB»). `brillo` > 0 hace que emita luz."""
        if (color, brillo) not in self._materiales:
            m = bpy.data.materials.new(f"{color}-{brillo}")
            m.use_nodes = True
            n = m.node_tree.nodes["Principled BSDF"]
            n.inputs["Base Color"].default_value = _lineal(color)
            n.inputs["Roughness"].default_value = 0.45
            if brillo:
                n.inputs["Emission Color"].default_value = _lineal(color)
                n.inputs["Emission Strength"].default_value = brillo
            self._materiales[(color, brillo)] = m
        return self._materiales[(color, brillo)]

    def _listo(self, color, brillo):
        o = bpy.context.object
        o.data.materials.append(self.material(color, brillo))
        return o

    def fondo(self, color="crema"):
        """Fondo liso del color exacto, con un piso invisible que solo recibe las sombras (sin horizonte)."""
        world = bpy.data.worlds.new("fondo")
        world.use_nodes = True
        nodos, union = world.node_tree.nodes, world.node_tree.links
        ve, luz = nodos["Background"], nodos.new("ShaderNodeBackground")  # lo que ve la cámara / lo que ilumina
        ve.inputs[0].default_value = _lineal(color)
        luz.inputs[0].default_value, luz.inputs[1].default_value = (1, 1, 1, 1), 0.45
        rayo, mezcla = nodos.new("ShaderNodeLightPath"), nodos.new("ShaderNodeMixShader")
        union.new(rayo.outputs["Is Camera Ray"], mezcla.inputs[0])
        union.new(luz.outputs[0], mezcla.inputs[1])
        union.new(ve.outputs[0], mezcla.inputs[2])
        union.new(mezcla.outputs[0], nodos["World Output"].inputs[0])
        self.scene.world = world
        bpy.ops.mesh.primitive_plane_add(size=200)
        bpy.context.object.is_shadow_catcher = True
        return bpy.context.object

    def luz(self, desde=(5, -6, 9), fuerza=1.7):
        bpy.ops.object.light_add(type="SUN", location=desde)
        o = bpy.context.object
        o.rotation_euler = (-Vector(desde)).to_track_quat("-Z", "Y").to_euler()
        o.data.energy, o.data.angle = fuerza, 0.15
        return o

    def caja(self, medidas=(1, 1, 1), en=(0, 0, 0), color="amarillo", brillo=0.0, bisel=0.03):
        """Caja apoyada en `en` (el punto es el centro de su base, así `crecer` la levanta desde el suelo)."""
        x, y, z = medidas
        vs = [(a * x / 2, b * y / 2, c * z) for c in (0, 1) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        caras = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        malla = bpy.data.meshes.new("caja")
        malla.from_pydata(vs, [], caras)
        o = bpy.data.objects.new("caja", malla)
        o.location = en
        self.scene.collection.objects.link(o)
        bpy.context.view_layer.objects.active = o
        if bisel:
            m = o.modifiers.new("bisel", "BEVEL")
            m.width, m.segments = bisel, 2
        return self._listo(color, brillo)

    def cilindro(self, radio=0.5, alto=1.0, en=(0, 0, 0), color="amarillo", brillo=0.0):
        bpy.ops.mesh.primitive_cylinder_add(radius=radio, depth=alto, vertices=64, location=(en[0], en[1], en[2] + alto / 2))
        bpy.ops.object.shade_smooth(use_auto_smooth=True)
        return self._listo(color, brillo)

    def texto(self, texto, en=(0, 0, 0), alto=0.6, color="tinta", brillo=0.0, parado=True, grosor=0.05):
        """Texto en relieve. `parado` lo pone de frente a la cámara; si no, queda acostado en el piso."""
        bpy.ops.object.text_add(location=en, rotation=(math.pi / 2 if parado else 0, 0, 0))
        d = bpy.context.object.data
        d.body, d.size, d.extrude, d.align_x = texto, alto, grosor, "CENTER"
        fuente = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
        if fuente.exists():  # la de Blender no trae todos los acentos
            d.font = bpy.data.fonts.load(str(fuente), check_existing=True)
        return self._listo(color, brillo)

    def crecer(self, o, desde=0.0, dura=0.6):
        """El objeto crece hacia arriba desde su base entre `desde` y `desde + dura`; antes no se ve."""
        if desde > 0:
            for visible, cuadro in ((False, 0), (True, math.ceil(self._cuadro(desde)))):
                o.hide_render = not visible
                o.keyframe_insert("hide_render", frame=cuadro)
        final = o.scale.z
        o.scale.z = 0.001
        o.keyframe_insert("scale", index=2, frame=self._cuadro(desde))
        o.scale.z = final
        o.keyframe_insert("scale", index=2, frame=self._cuadro(desde + dura))

    def mover(self, o, a, desde=0.0, dura=0.8):
        """El objeto va desde donde está hasta `a`."""
        o.keyframe_insert("location", frame=self._cuadro(desde))
        o.location = a
        o.keyframe_insert("location", frame=self._cuadro(desde + dura))

    def camara(self, mira=(0, 0, 1), distancia=10.0, altura=5.0, angulo=-60, giro=25, lente=50):
        """Cámara que mira a `mira` y gira `giro` grados alrededor durante todo el clip (0 = fija). Con -90 mira de frente.

        El lado corto del cuadro abarca siempre lo mismo (~0,72 × distancia con lente 50): la misma escena sirve en
        `card`, `demo` y `fullscreen` sin que se corte."""
        eje = bpy.data.objects.new("eje", None)
        eje.location = mira
        self.scene.collection.objects.link(eje)
        bpy.ops.object.camera_add(location=(distancia, 0, altura))
        cam = bpy.context.object
        cam.parent, cam.data.lens = eje, lente
        seguir = cam.constraints.new("TRACK_TO")
        seguir.target, seguir.track_axis, seguir.up_axis = eje, "TRACK_NEGATIVE_Z", "UP_Y"
        for t, grados in ((0, angulo), (self.segundos, angulo + giro)):
            eje.rotation_euler.z = math.radians(grados)
            eje.keyframe_insert("rotation_euler", index=2, frame=self._cuadro(t))
        for k in eje.animation_data.action.fcurves[0].keyframe_points:
            k.interpolation = "LINEAR"
        self.scene.camera = cam
        return cam


def _hay_limpiador():
    """El Blender de Ubuntu viene sin OpenImageDenoise; ahí el ruido se baja solo con más muestras."""
    import _cycles

    return bool(getattr(_cycles, "with_openimagedenoise", False))


def main():
    cfg = json.loads(sys.argv[sys.argv.index("--") + 1])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    e = Estudio(cfg["seconds"], cfg["fps"])
    spec = importlib.util.spec_from_file_location("escena_del_video", cfg["scene"])
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.escena(e)

    s = bpy.context.scene
    if s.camera is None:
        raise SystemExit("La escena no tiene cámara: llama a e.camara(...)")
    s.render.engine = "CYCLES"
    s.cycles.device = "CPU"
    s.cycles.samples = cfg["samples"]
    s.cycles.max_bounces = 3
    s.cycles.use_denoising = _hay_limpiador()
    s.render.use_persistent_data = True  # no reconstruye la escena entera en cada cuadro
    s.view_settings.view_transform = "Standard"  # colores de la marca tal cual, sin el filtro de cine
    s.render.resolution_x, s.render.resolution_y = cfg["width"], cfg["height"]
    s.render.resolution_percentage = 100
    s.render.fps = cfg["fps"]
    lente = s.camera.data  # el lado corto manda, para que nada se corte al cambiar de formato
    lente.sensor_width = lente.sensor_height = 36
    lente.sensor_fit = "VERTICAL" if cfg["width"] > cfg["height"] else "HORIZONTAL"
    s.render.image_settings.file_format = "PNG"
    for cuadro in cfg["frames"]:
        s.frame_set(cuadro)
        s.render.filepath = str(Path(cfg["out"]) / f"{cuadro:04d}.png")
        bpy.ops.render.render(write_still=True)


main()
