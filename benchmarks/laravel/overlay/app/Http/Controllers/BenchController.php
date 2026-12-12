<?php

namespace App\Http\Controllers;

use App\Models\User;

class BenchController extends Controller
{
    public function plaintext()
    {
        return 'Hello, World!';
    }

    public function json()
    {
        return ['message' => 'Hello, World!'];
    }

    public function db()
    {
        return User::find(random_int(1, 1000));
    }

    public function users()
    {
        return User::query()->orderBy('id')->limit(20)->get();
    }

    public function page()
    {
        return view('users', ['users' => User::query()->orderBy('id')->limit(20)->get()]);
    }
}
