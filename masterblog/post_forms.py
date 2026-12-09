"""Creating Post Form with Flask-WTF"""

from flask_wtf import FlaskForm
from wtforms.validators import DataRequired, Length
from wtforms import StringField, SubmitField, TextAreaField


class BlogForm(FlaskForm):
    """docs"""

    author = StringField("Author", validators=[DataRequired(), Length(max=100)])
    title = StringField("Title", validators=[DataRequired(), Length(max=200)])
    content = TextAreaField("Content", validators=[DataRequired(), Length(max=10_000)])
    submit = SubmitField("Submit")
