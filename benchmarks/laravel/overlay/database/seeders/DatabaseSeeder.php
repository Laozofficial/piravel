<?php

namespace Database\Seeders;

use Illuminate\Database\Seeder;
use Illuminate\Support\Facades\DB;

class DatabaseSeeder extends Seeder
{
    /** One thousand users, the same rows the Venom app seeds. */
    public function run(): void
    {
        if (DB::table('users')->count() >= 1000) {
            return;
        }
        DB::table('users')->delete();
        $rows = [];
        for ($number = 1; $number <= 1000; $number++) {
            $rows[] = ['name' => "User $number", 'email' => "user$number@example.com", 'password' => 'not-a-real-hash',
                'created_at' => '2026-01-01 00:00:00', 'updated_at' => '2026-01-01 00:00:00'];
        }
        foreach (array_chunk($rows, 250) as $chunk) {
            DB::table('users')->insert($chunk);
        }
    }
}
