Decisions
=========

.. automodule:: segmind.decisions
   :members:
   :undoc-members:
   :show-inheritance:

Decision models answer typed questions about a ``state`` with probabilities.
Every decision model takes the same request, so one body can be compared
across models.

Verbs
-----

* :meth:`SegmindClient.decide_sync` - one blocking ``/v1`` call, returns a :class:`DecisionResponse`
* :meth:`SegmindClient.decide` - async (v2), returns a :class:`DecisionResponse`
* :meth:`SegmindClient.submit_decision` - async (v2), returns an :class:`AsyncDecisionJob`

The same three are available at module level (``segmind.decide_sync`` and so on).

Question Builders
-----------------

* :func:`noul` - yes/no, answered with the probability of yes
* :func:`choice` - one of a set of options, with a probability per option
* :func:`score` - a point on an ordered scale (levels lowest first)
* :func:`box` - where something is in the image, as edges in [0, 1]

Reading Answers
---------------

:meth:`DecisionResponse.probability`, :meth:`DecisionResponse.choice`,
:meth:`DecisionResponse.score` and :meth:`DecisionResponse.box` return ``None``
for an answer whose status is ``refused`` or ``error``, never ``0``.
:meth:`DecisionResponse.answer` returns the full answer whatever its status.
