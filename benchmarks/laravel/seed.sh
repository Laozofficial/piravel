#!/bin/sh
# Runs after the image's own migration step: the same thousand users the other apps get
cd /var/www/html && php artisan db:seed --force
