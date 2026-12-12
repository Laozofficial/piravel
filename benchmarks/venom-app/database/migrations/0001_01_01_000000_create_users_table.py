from venomorm import Migration, Schema


class CreateUsersTable(Migration):
    def up(this):
        with Schema.create('users') as table:
            table.id()
            table.string('name')
            table.string('email').unique()
            table.timestamp('email_verified_at').nullable()
            table.string('password')
            table.rememberToken()
            table.timestamps()

        with Schema.create('password_reset_tokens') as table:
            table.string('email').primary()
            table.string('token')
            table.timestamp('created_at').nullable()

        with Schema.create('sessions') as table:
            table.string('id').primary()
            table.unsignedBigInteger('user_id').nullable().index()
            table.string('ip_address', 45).nullable()
            table.text('user_agent').nullable()
            table.longText('payload')
            table.integer('last_activity').index()

    def down(this):
        Schema.dropIfExists('sessions')
        Schema.dropIfExists('password_reset_tokens')
        Schema.dropIfExists('users')
