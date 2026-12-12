<?php

use App\Http\Controllers\BenchController;
use Illuminate\Support\Facades\Route;

// Every route in this file is prefixed with /api and uses the api middleware group.

Route::get('/plaintext', [BenchController::class, 'plaintext']);
Route::get('/json', [BenchController::class, 'json']);
Route::get('/db', [BenchController::class, 'db']);
Route::get('/users', [BenchController::class, 'users']);
