typedef unsigned char Boolean;
extern Boolean OTStrEqual(const char *a, const char *b);
static const char *names[] = { "tcp", "udp", 0 };
static Boolean match(void *cfg)
{
    int i;
    for (i = 0; names[i]; i++)
        if (OTStrEqual((const char *)cfg + 0x34, names[i]))
            return 1;
    return 0;
}
long OTSetupConfigurator(void *matcher, void *creator, Boolean *flag)
{
    *flag = 1;
    *(void **)matcher = (void *)match;
    *(void **)creator = 0;
    return 0;
}
