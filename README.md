# MiniShop - Labor-Projekt (Microservices + Docker + Kubernetes)

## Architektur

```
Browser  ──►  frontend
:5000  (Flask, statische SPA)
              └──►  product-service  :5001  (CRUD Produkte, PostgreSQL)
              └──►  order-service   :5002  (Bestellungen, ruft product-service auf)
                                           │
                                    PostgreSQL :5432
```

## API-Endpunkte - product-service

| Methode | Pfad                        | Beschreibung                           |
| ------- | --------------------------- | -------------------------------------- |
| GET     | /products                   | Alle Produkte                          |
| GET     | /products/{id}              | Einzelnes Produkt                      |
| POST    | /products                   | Neues Produkt anlegen (is_custom=true) |
| PUT     | /products/{id}              | Eigenes Produkt bearbeiten             |
| DELETE  | /products/{id}              | Eigenes Produkt löschen                |
| POST    | /products/{id}/reduce-stock | Lager reduzieren (intern)              |

> Seed-Produkte (is_custom=false) können weder bearbeitet noch gelöscht werden → HTTP 403.

---

## Schnellstart - Docker Compose

```bash
docker compose up --build
# http://localhost:5000
```

---

## Kubernetes - Docker Desktop (Windows)

### Voraussetzungen

- Docker Desktop installiert
- Kubernetes in Docker Desktop aktiviert: **Settings → Kubernetes → Enable Kubernetes**
- Docker Hub Account (kostenlos auf hub.docker.com)
- `kubectl` verfügbar (wird automatisch mit Docker Desktop installiert)

### Schritt 1 - Docker Compose stoppen

```bash
docker compose down
```

### Schritt 2 - Images bauen

```bash
docker build -t minishop/product-service:latest ./product-service

docker build -t minishop/order-service:latest   ./order-service

docker build -t minishop/frontend:latest        ./frontend
```

### Schritt 3 - Images auf Docker Hub

Die YAML-Dateien referenzieren bereits das Repository `baranking/` auf Docker Hub.

Die Images sind öffentlich auf Docker Hub verfügbar (baranking/product-service,
baranking/order-service, baranking/frontend) - kein Build und kein Account nötig.

Kubernetes zieht sie automatisch beim Deployen.

### Schritt 4 - Kubernetes deployen

```bash
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/
```

### Schritt 5 - Status prüfen

```bash
kubectl get pods -n minishop
```

Alle Pods müssen `STATUS = Running` und `READY = 1/1` zeigen, bevor weitergemacht wird.

### Schritt 6 - Port-Forward starten (alle 3 auf einmal)

```powershell
Start-Job { kubectl port-forward service/product-service 5001:5001 -n minishop }
Start-Sleep 2
Start-Job { kubectl port-forward service/order-service 5002:5002 -n minishop }
Start-Sleep 2
kubectl port-forward service/frontend 5000:80 -n minishop
```

Alle drei Forwards müssen gleichzeitig laufen. Bei Problemen Strg+c und nochmal den Befehl oben ausführen.

### Schritt 7 - Im Browser öffnen

```
http://localhost:5000
```

Wenn die Seite lädt, alle 3 Service-Chips grün sind und Produkte angezeigt werden:
**Kubernetes läuft erfolgreich.**
