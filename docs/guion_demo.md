# Guion de demo (7 minutos)

| Min | Qué muestras | Qué dices |
|---|---|---|
| 0:00–1:00 | Pestaña **Contexto** (serie histórica) | El problema: el volumen cambió de forma abrupta y los totales no explican la estructura territorial. Pregunta del proyecto. |
| 1:00–2:00 | Diagrama de arquitectura | Datos → ETL → modelo → base de datos → API → tablero, todo en AWS. |
| 2:00–3:30 | Pestaña **Mapa** | Qué es un grupo (entidades con perfil parecido). Cambia el año; resalta Puebla. |
| 3:30–4:30 | Pestaña **Perfiles y equidad** | Mostrar conteos de mujeres y hombres en un municipio de Puebla, denominador y porcentaje en enero–septiembre. Relacionar el perfil mensual y la silueta con la incertidumbre de la asignación. |
| 4:30–5:15 | Pestaña **Cambio de régimen** | Modelo entrenado hasta el año de corte; cuántas entidades cambian de grupo después. |
| 5:15–6:00 | Pestaña **Asistente** | La IA explica un grupo usando solo sus estadísticas. |
| 6:00–6:30 | `/docs` de la API en el navegador | Endpoints, validación con Pydantic, base de datos PostgreSQL. |
| 6:30–7:00 | Limitaciones y ética | Eventos registrados ≠ flujo real; sin causalidad; datos agregados. |

## Preguntas probables
- **¿Por qué no supervisado?** No existe una etiqueta oficial de "tipo de territorio".
- **¿Por qué proporciones?** Para comparar perfiles y no tamaños; si no, los grupos solo separarían entidades grandes de pequeñas.
- **¿Cómo sabes que los grupos son buenos?** Silueta y Davies-Bouldin (separación), estabilidad por remuestreo (robustez) y el chequeo sin variable de tamaño.
- **¿Qué no puede decir este modelo?** Causas, flujo real ni personas únicas; solo describe cómo se parecen los registros.
- **¿Qué hace la IA?** Redacta explicaciones desde las estadísticas del grupo; no ve datos individuales ni decide nada.

## Plan B
Ten una grabación de pantalla de esta demo y la app corriendo también en tu laptop.
