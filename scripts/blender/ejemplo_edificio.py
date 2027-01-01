"""Ejemplo de escena para `render3d`: un edificio que se levanta piso a piso y un departamento que se destaca.

    python -m app.cli render3d scripts/blender/ejemplo_edificio.py --out trabajo/prueba/materiales/edificio.mp4 --seconds 3
"""


def escena(e):
    e.fondo("crema")
    e.luz()
    for piso in range(6):
        losa = e.caja((3.4, 2.4, 0.12), en=(0, 0, piso * 0.7), color="tinta")
        e.crecer(losa, desde=piso * 0.18, dura=0.3)
        for lado in (-1, 1):
            destacado = piso == 3 and lado == 1
            depto = e.caja((1.5, 2.1, 0.56), en=(lado * 0.8, 0, piso * 0.7 + 0.12), color="blanco")
            e.crecer(depto, desde=piso * 0.18 + 0.1, dura=0.3)
            if destacado:  # sale del edificio cuando ya está completo
                depto.data.materials[0] = e.material("amarillo", brillo=0.25)
                e.mover(depto, (lado * 0.8 + 0.9, -0.9, piso * 0.7 + 0.12), desde=1.6, dura=0.6)
    e.camara(mira=(0, 0, 2.1), distancia=9, altura=3, angulo=-70, giro=25)
