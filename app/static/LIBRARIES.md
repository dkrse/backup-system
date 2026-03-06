# Local JavaScript and CSS Libraries

The application contains all necessary libraries locally for offline use.

## Libraries

### Bootstrap 5.3.0
- **CSS**: `/static/css/bootstrap.min.css`
- **JS**: `/static/js/bootstrap.bundle.min.js`
- **License**: MIT
- **Source**: https://getbootstrap.com/

### Bootstrap Icons 1.11.0
- **CSS**: `/static/css/bootstrap-icons.css`
- **Fonts**: `/static/fonts/bootstrap-icons.woff`, `/static/fonts/bootstrap-icons.woff2`
- **License**: MIT
- **Source**: https://icons.getbootstrap.com/

### Chart.js 4.4.0
- **JS**: `/static/js/chart.min.js`
- **License**: MIT
- **Source**: https://www.chartjs.org/

## Offline Support

The application works completely offline. All libraries are downloaded and stored locally.

## Updating Libraries

To update libraries:

```bash
# Bootstrap CSS
wget https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css -O app/static/css/bootstrap.min.css

# Bootstrap JS
wget https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js -O app/static/js/bootstrap.bundle.min.js

# Bootstrap Icons CSS
wget https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.0/font/bootstrap-icons.css -O app/static/css/bootstrap-icons.css

# Bootstrap Icons Fonts
wget https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.0/font/fonts/bootstrap-icons.woff -O app/static/fonts/bootstrap-icons.woff
wget https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.0/font/fonts/bootstrap-icons.woff2 -O app/static/fonts/bootstrap-icons.woff2

# Chart.js
wget https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js -O app/static/js/chart.min.js

# Fix font paths
sed -i 's|url("./fonts/|url("../fonts/|g' app/static/css/bootstrap-icons.css
```
