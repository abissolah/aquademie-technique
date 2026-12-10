from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0036_groupe_voyage'),
    ]

    operations = [
        migrations.CreateModel(
            name='ListeAttenteSeance',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('date_inscription', models.DateTimeField(auto_now_add=True)),
                ('covoiturage', models.CharField(blank=True, choices=[('none', 'Je ne souhaite pas de covoiturage'), ('propose', 'Je peux proposer du covoiturage'), ('besoin', "J'aurai besoin de covoiturage")], max_length=10, null=True, verbose_name='Covoiturage')),
                ('lieu_covoiturage', models.CharField(blank=True, max_length=200, null=True, verbose_name='Lieu de prise en charge du covoiturage')),
                ('personne', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='listes_attente_seance', to='gestion.adherent')),
                ('seance', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='liste_attente', to='gestion.seance')),
            ],
            options={
                'ordering': ['date_inscription'],
                'unique_together': {('seance', 'personne')},
            },
        ),
    ]
