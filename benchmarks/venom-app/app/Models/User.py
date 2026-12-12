from venom import Authenticatable, HasApiTokens, MustVerifyEmail
from venomorm import HasFactory, Model


class User(HasFactory, Model, Authenticatable, HasApiTokens, MustVerifyEmail):
    fillable = ['name', 'email', 'password']
    hidden = ['password', 'remember_token']
    casts = {'email_verified_at': 'datetime'}

    # Relationships are methods, as in Laravel:
    #
    # def posts(this):
    #     return this.hasMany('Post')                     # posts.user_id
    #
    # def profile(this):
    #     return this.hasOne('Profile')                   # profiles.user_id
    #
    # def latestPost(this):
    #     return this.hasOne('Post').latestOfMany()       # the newest of the user's posts
    #
    # def team(this):
    #     return this.belongsTo('Team')                   # users.team_id
    #
    # def roles(this):
    #     return this.belongsToMany('Role')               # pivot table role_user
    #
    # def comments(this):
    #     return this.hasManyThrough('Comment', 'Post')   # comments on the user's posts
    #
    # user.posts is the loaded collection; user.posts() is the relationship, for
    # user.posts().create({...}) or user.posts().where('published', True).get().
