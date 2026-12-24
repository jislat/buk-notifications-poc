# Historial y simulador

Capturas de la PoC, con los datos de la demo.

## Historial

Página de solo lectura, en `localhost:8000`. Filtra por empresa, persona y estado, y el resultado se actualiza al
cambiar cada filtro. A la persona se la busca por nombre, dirección o número. Al abrir un envío se ve su contenido,
quién lo originó y su recorrido. Parte vacío, con un botón para simular el primer envío de la empresa elegida.

![Historial de notificaciones](historial.png)

## Simulador

En `localhost:8000/enviar`. Se elige la empresa, el equipo y las personas, con los datos que cada una tiene
registrados. Al apagar un canal y enviar, el resultado muestra por dónde salió cada aviso y por qué.

![Simulador: empresa, equipo y personas](simulador.png)

En "Más pruebas" hay tres casos borde. En este, seis equipos escriben a la vez a una persona y la empresa permite 3
avisos al día: se omiten 2 y la alerta crítica sale igual.

![Seis equipos a la vez con límite diario](limite-diario.png)

La PoC omite lo que excede el límite. En la solución final esos avisos esperan a que haya cupo.
