# Mediciones de la PoC

Respaldo del requisito 9 y del máximo de 1.000 personas por llamada.

| Prueba local, en un MacBook Air | Resultado |
| --- | --- |
| 200 llamadas a `send()` a la vez, con 10 conexiones | Unas 2.000 por segundo (se piden 139) |
| 8.000 correos simulados de 200 ms, con 3 workers | 29,1 s (275 por segundo), sin repetidos |
| Pruebas automáticas | 112 de 112 |

## Cuánto tarda `send()` según las personas

| Personas por llamada | Tiempo (mediana) |
| --- | --- |
| 1 | 1 ms |
| 100 | 4 ms |
| **1.000** | **31 ms** |
| 5.000 | 160 ms |
| 10.000 | 325 ms |

Con `conn`, ese tiempo se suma a la transacción del módulo. Por eso el máximo parte en 1.000, y se puede configurar
(`MAX_RECIPIENTS`). Se midió con las estadísticas de la base al día. En una base recién creada, sin estadísticas, 1.000
personas tardaron unos 240 ms y 5.000, más de 6 segundos.

## Qué no demuestran

Son mediciones locales, con PostgreSQL como cola y un proveedor simulado. Aparte, SendGrid aceptó un correo real. Muestran
que `send()` tiene holgura, pero no miden SQS ni reemplazan una prueba de carga en la infraestructura real.
