Pasos que hay que seguir para poder abrir el mapa
0. Instalar las dependencias
Si alguna de las dependencias del archivo requirements.txt no está instalada, ejecutar el siguiente comando en una terminal situada en la carpeta del proyecto: 'python -m pip install -r requirements.txt'. Se recomienda usar siempre 'python -m pip' para asegurarnos de que las librerías se instalan en el mismo Python con el que se ejecutará el servidor. También se puede ejecutar desde otra terminal indicando la ruta completa al archivo requirements.txt en tu ordenador.
1. Arrancar el servidor OSRM
Inicia Docker Desktop.
Si ya has creado el contenedor en otra ocasion ejecutar : 'docker start osrm-server'
Si no has creado el contenedor previamente en una terminal situada en la raíz del proyecto ejecutar el siguiente comando.
En Windows: docker run -t -i -p 5000:5000 -v "%cd%/osrm:/data" osrm/osrm-backend osrm-routed --algorithm mld /data/madrid-latest.osrm
En MacOS o Linux: docker run -t -i -p 5000:5000 -v "${PWD}/osrm:/data" osrm/osrm-backend osrm-routed --algorithm mld /data/madrid-latest.osrm
2. Abrir las funciones necesarias del backend
Cuando todas las dependencias estén instaladas, abrir una terminal en la carpeta del proyecto y ejecutar el siguiente comando.
En Windows: python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
En MacOS o Linux: python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
3. Activar el servidor 5500
En otra terminal distinta, también situada en la carpeta del proyecto, ejecutar el siguiente comando.
En Windows: python.exe -m http.server 5500
En MacOS o Linux: python -m http.server 5500
4. Abrir el mapa de la simulación
Cuando todos los servicios estén ejecutándose, abrir el siguiente enlace en el navegador (o hacer control + click): http://127.0.0.1:5500/frontend/map.html