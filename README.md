# Simulador de monitor multiparámetros de signos vitales

Monitor de signos vitales simulado que se ve en el navegador y se controla por red desde cualquier PC, tablet o móvil. Muestra ECG, pletismografía, respiración, SpO₂, frecuencia cardíaca, presión no invasiva y temperatura, con una interfaz inspirada en los monitores clásicos (Mindray, Nihon Kohden).

Es una herramienta de **simulación, formación y pruebas**. No es un dispositivo médico ni sirve para verificaciones clínicas.

## Capturas

| Paciente normal | Alarma por SpO₂ baja |
|---|---|
| ![Monitor con paciente normal](docs/captura_monitor.png) | ![Monitor con alarma de hipoxia](docs/captura_alarma_hipoxia.png) |

Render aproximado de la futura versión autónoma ESP32 + VGA (512×384, 64 colores):

![Render VGA](docs/vga_512x384_normal.png)

## Características

- Curvas en tiempo real con barrido: ECG II, pletismografía y respiración.
- Parámetros: FC, SpO₂, FR, presión (PAM calculada) y temperatura.
- Ritmos: sinusal, fibrilación auricular, taquicardia ventricular, fibrilación ventricular y asistolia.
- 10 escenarios predefinidos (normal, shock, hipoxia, fiebre, asistolia...).
- Alarmas de prioridad media (amarillo) y crítica (rojo parpadeante) con barra de mensajes.
- Sonido: pitido de pulso con tono según SpO₂ y tonos de alarma, con volumen ajustable.
- Panel de control web y API REST, con token opcional.
- Un solo archivo, sin dependencias: solo Python 3.8 o superior.

## Uso

```
python monitor_vital.py
```

Opciones:

| Opción | Descripción |
|---|---|
| `--port 9000` | Puerto (por defecto 8080) |
| `--host 127.0.0.1` | Solo accesible desde el propio equipo (por defecto `0.0.0.0`, toda la red) |
| `--token CLAVE` | Exige la clave para cambiar valores |

Al arrancar se muestran las direcciones:

- **Monitor:** `http://IP:8080/` (pantalla completa con F11)
- **Control:** `http://IP:8080/control` (con token: `/control?token=CLAVE`)

El navegador exige pulsar **Activar sonido** una vez en el monitor para habilitar el audio. En Windows, si otros equipos no conectan, permite Python en el Firewall (red privada).

## API REST

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/api/state` | Estado actual |
| POST | `/api/state` | Cambia valores (JSON parcial) |
| GET | `/api/presets` | Lista de escenarios |
| POST | `/api/preset/<nombre>` | Aplica un escenario |
| GET | `/api/events` | Flujo de cambios en tiempo real (SSE) |

Campos del estado:

| Campo | Rango o valores |
|---|---|
| `hr` | 0–250 lpm |
| `spo2` | 0–100 % |
| `rr` | 0–60 rpm |
| `sys` / `dia` | 0–260 / 0–160 mmHg |
| `temp` | 30–43 °C |
| `rhythm` | `sinus`, `afib`, `vtach`, `vfib`, `asystole` |
| `volume` | 0–100 % |
| `patient` | texto (máx. 40 caracteres) |
| `alarms`, `jitter` | `true` / `false` |

Ejemplos en PowerShell:

```powershell
Invoke-RestMethod -Method Post http://localhost:8080/api/state `
  -ContentType application/json -Body '{"hr":140,"spo2":88}' `
  -Headers @{"X-Token"="CLAVE"}

Invoke-RestMethod -Method Post http://localhost:8080/api/preset/Shock `
  -Headers @{"X-Token"="CLAVE"}
```

Con `curl`:

```
curl -X POST http://localhost:8080/api/state -H "Content-Type: application/json" -H "X-Token: CLAVE" -d '{"hr":140,"spo2":88}'
```

Los nombres de escenario con espacios van codificados en la URL (por ejemplo `Taquicardia%20ventricular`).

## Límites de alarma

| Parámetro | Límites |
|---|---|
| FC | 50–120 lpm (arritmias letales: crítica) |
| SpO₂ | menor de 90 % (menor de 80 %: crítica) |
| FR | 8–30 rpm |
| Presión sistólica | 90–180 mmHg |
| Temperatura | 35,0–38,5 °C |

## Estructura del repositorio

```
monitor_vital.py      servidor y páginas del monitor y del control
docs/                 capturas y renders
CLAUDE.md             contexto del proyecto para asistentes de desarrollo
.claude/agents/       definición del agente del proyecto
```

## Hoja de ruta

- Versión autónoma con ESP32 y salida VGA (placa LILYGO TTGO VGA32 y librería FabGL).
- Límites de alarma editables, medición de PNI con brazalete y 12 derivaciones en pantalla.
- Simulador de señales ECG por hardware (salida en milivoltios para equipos de 3, 5 y 10 electrodos).

## Seguridad

El servidor queda accesible en la red local. Usa `--token` para evitar cambios no autorizados o `--host 127.0.0.1` si solo lo usas en tu equipo.

## Licencia

Por definir.
