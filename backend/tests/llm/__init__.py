"""Tests du fournisseur Groq — **sans aucun accès réseau**.

Chaque test double le transport HTTP : une réponse est fabriquée, jamais
demandée à Groq. Le but est de prouver le comportement du client dans les
situations qui comptent : succès, quota atteint, panne, délai dépassé,
modèle retiré, sortie illisible, circuit ouvert.
"""
